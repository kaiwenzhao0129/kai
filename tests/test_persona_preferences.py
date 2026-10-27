"""Track C: a persona's own preferences, and everything else shared."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.context import ContextBuilder
from kai.brain import Brain
from kai.memory import Kind, Memory, Scope
from kai.memory.store import Store

KAI = Scope(None)
RIN = Scope("rin")


def _contents(records) -> set[str]:
    return {r.content for r in records}


# -- storing -----------------------------------------------------------------------


def test_only_a_preference_can_belong_to_a_persona() -> None:
    memory = Memory.in_memory()
    nickname = memory.store(
        "The user wants to be called Master", kind=Kind.PREFERENCE, persona_id="rin"
    )
    fact = memory.store("The user is moving to UCSD", persona_id="rin")
    assert nickname.persona_id == "rin"
    assert fact.persona_id is None  # about the user, whoever is speaking


def test_the_same_preference_under_another_persona_becomes_shared() -> None:
    memory = Memory.in_memory()
    said = "The user prefers short answers"
    memory.store(said, kind=Kind.PREFERENCE, persona_id="rin")
    again = memory.store(said, kind=Kind.PREFERENCE, persona_id="rin")
    assert again.persona_id == "rin"  # the same persona keeps it
    widened = memory.store(said, kind=Kind.PREFERENCE, persona_id="kaede")
    assert widened.persona_id is None  # said to two characters: about the user
    assert memory.store(said, kind=Kind.PREFERENCE, persona_id="rin").persona_id is None


def test_a_near_duplicate_under_kai_widens_it_too() -> None:
    vectors = {
        "Call the user Master": (1.0, 0.0),
        "Call the user master.": (0.999, 0.04),
    }
    memory = Memory(
        Store(":memory:"),
        embedder=lambda texts: [vectors.get(t, (0.0, 1.0)) for t in texts],
        embed_model="fake",
    )
    first = memory.store("Call the user Master", kind=Kind.PREFERENCE, persona_id="rin")
    second = memory.store("Call the user master.", kind=Kind.PREFERENCE)
    assert second.id == first.id
    assert second.persona_id is None


# -- reading -----------------------------------------------------------------------


def _seeded() -> Memory:
    memory = Memory.in_memory()
    memory.store("Call the user Master", kind=Kind.PREFERENCE, persona_id="rin")
    memory.store("Answer the user briefly", kind=Kind.PREFERENCE)
    memory.store("The user owns an RTX 3080", importance=3)
    return memory


def test_recall_shows_shared_plus_the_speakers_own() -> None:
    memory = _seeded()
    assert "Call the user Master" not in _contents(memory.recall(scope=KAI))
    assert "Call the user Master" in _contents(memory.recall(scope=RIN))
    assert "Call the user Master" not in _contents(memory.recall(scope=Scope("kaede")))
    # Unscoped readers - the API, the diary - see everything.
    assert len(memory.recall()) == 3


def test_search_and_context_are_scoped() -> None:
    memory = _seeded()
    assert memory.search("Master", scope=KAI) == []
    assert _contents(memory.search("Master", scope=RIN)) == {"Call the user Master"}
    assert "Call the user Master" not in _contents(
        memory.context_for("what should you call me, Master?", scope=KAI)
    )


def test_the_vector_scan_is_scoped_as_well() -> None:
    memory = Memory(
        Store(":memory:"),
        embedder=lambda texts: [(1.0, 0.0) for _ in texts],
        embed_model="fake",
    )
    memory.store("Rin calls the user Master", kind=Kind.PREFERENCE, persona_id="rin")
    memory.store("The user drinks oolong tea", kind=Kind.FACT)
    found = memory.context_for("what name do you use", scope=KAI)
    assert _contents(found) == {"The user drinks oolong tea"}


def test_the_context_builder_speaks_as_the_persona() -> None:
    memory = _seeded()
    as_kai, _, _ = ContextBuilder(memory=memory).recall("Please explain the plan")
    as_rin, _, _ = ContextBuilder(memory=memory, persona_id="rin").recall(
        "Please explain the plan"
    )
    assert "Master" not in (as_kai or "")
    assert "Call the user Master" in (as_rin or "")
    assert "Answer the user briefly" in (as_kai or "")
    assert "Answer the user briefly" in (as_rin or "")


# -- distilling --------------------------------------------------------------------


def _talk(memory: Memory, persona: str | None) -> int:
    conversation = memory.start_conversation().id
    memory.add_turn(
        conversation, "user", "From now on call me Master.", persona_id=persona
    )
    memory.add_turn(
        conversation,
        "assistant",
        "Hmph. Fine, Master. You're hopeless.",
        persona_id=persona,
    )
    return conversation


PROPOSALS = json.dumps(
    [
        {
            "kind": "preference",
            "content": "The user wants to be called Master",
            "importance": 3,
            "only_with": True,
        },
        {
            "kind": "preference",
            "content": "The user likes short replies",
            "importance": 2,
        },
        {
            "kind": "fact",
            "content": "The user is a student",
            "importance": 2,
            "only_with": True,
        },
    ]
)


def test_a_persona_conversation_is_attributed_and_scoped() -> None:
    memory = Memory.in_memory()
    asked: list[str] = []

    def distiller(prompt: str) -> str:
        asked.append(prompt)
        return PROPOSALS

    kept = memory.distil(_talk(memory, "rin"), distiller)
    prompt = asked[0]
    assert "assistant (Rin): Hmph." in prompt
    assert "What Rin said is Rin's, never the user's" in prompt
    scopes = {r.content: r.persona_id for r in kept}
    assert scopes == {
        "The user wants to be called Master": "rin",
        "The user likes short replies": None,
        "The user is a student": None,  # a fact is never one persona's
    }
    assert all(not r.confirmed for r in kept)  # still inferred: nothing acts yet


def test_kai_herself_is_distilled_as_before() -> None:
    memory = Memory.in_memory()
    asked: list[str] = []

    def distiller(prompt: str) -> str:
        asked.append(prompt)
        return PROPOSALS

    kept = memory.distil(_talk(memory, None), distiller)
    assert "assistant: Hmph." in asked[0]
    assert "a character the user chose" not in asked[0]
    assert all(r.persona_id is None for r in kept)


# -- the database ------------------------------------------------------------------


def test_an_older_database_gains_the_column_as_shared(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    Store(path).close()
    with sqlite3.connect(path) as db:
        db.execute("DROP INDEX IF EXISTS memories_unique")
        db.execute("ALTER TABLE memories DROP COLUMN persona_id")
        db.execute("CREATE UNIQUE INDEX memories_unique ON memories (kind, content)")
        db.execute(
            "INSERT INTO memories (kind, content, importance, created_at, updated_at)"
            " VALUES ('preference', 'Be brief', 3, '2026-09-01', '2026-09-01')"
        )
        db.execute("PRAGMA user_version = 5")
    memory = Memory(Store(path))
    try:
        (record,) = memory.recall()
        assert record.persona_id is None
        assert memory.recall(scope=KAI) == [record]
    finally:
        memory.close()


# -- over HTTP ---------------------------------------------------------------------


def test_the_api_stores_and_shows_the_scope(
    config, adapter, memory, personality, planner, diary
) -> None:
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        stored = client.post(
            "/memory/store",
            json={
                "content": "Call the user Master",
                "kind": "preference",
                "persona_id": "rin",
            },
        )
        assert stored.status_code == 200
        assert stored.json()["persona_id"] == "rin"
        bad = client.post(
            "/memory/store", json={"content": "x y z", "persona_id": "Not An Id"}
        )
        assert bad.status_code == 422
