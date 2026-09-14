"""The top rung: a preference that keeps coming up becomes part of who Kai is.

`specs/phase-4.md` §4 ends with a table:

    Observed    Kaiwen prefers concise technical explanations
    Repeated    seen across many conversations
    Candidate   proposed as a trait rather than a preference
    Confirmed   Kaiwen agrees
    Learned     behaviour adapts automatically

Everything below `Candidate` existed. This is the rest of it, and the thing to
look at is what the endpoint *refuses*: three conditions, each one a sentence
from that document turned into a status code.
"""

from __future__ import annotations

import pytest

from kai.memory import EVIDENCE_TO_PROMOTE, Kind

PREFERENCE = "Prefers concise technical explanations without preamble."


def remembered(client, memory, *, kind=Kind.PREFERENCE, sources=3, confirm=True):
    record = None
    for i in range(sources):
        record = memory.store(
            PREFERENCE,
            kind=kind,
            source=f"conversation:{i}",
            # `inferred` is what decides whether it arrives confirmed, so an
            # unconfirmed fixture has to say so at the point of storing rather
            # than by not calling `confirm` afterwards.
            inferred=not confirm,
        )
    assert record is not None
    if confirm:
        memory.confirm(record.id)
    return record


@pytest.fixture
def candidate(client, memory):
    return remembered(client, memory)


# -- what a caller can see ----------------------------------------------------


def test_evidence_crosses_the_api(client, memory) -> None:
    """It gates promotion, so a caller that cannot read it cannot tell a
    candidate from a passing remark. `confirmed_at` spent a week being
    invisible in exactly this way."""
    remembered(client, memory, sources=2, confirm=False)
    body = client.get("/memory/observed?kind=preference").json()
    assert body[0]["evidence"] == 2


def test_candidates_name_the_conversations_behind_them(client, candidate) -> None:
    """A count on its own is a number a person has to trust."""
    body = client.get("/memory/candidates").json()
    assert len(body) == 1
    assert body[0]["memory"]["content"] == PREFERENCE
    assert body[0]["sources"] == ["conversation:0", "conversation:1", "conversation:2"]


def test_reading_candidates_promotes_nothing(client, candidate) -> None:
    before = client.get("/personality").json()["profile"]["traits"]
    client.get("/memory/candidates")
    assert client.get("/personality").json()["profile"]["traits"] == before


# -- promotion ----------------------------------------------------------------


def test_a_candidate_becomes_a_trait(client, candidate, adapter) -> None:
    response = client.post(
        "/personality/traits", json={"memory_id": candidate.id, "trait": "concise"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["profile"]["traits"]["concise"] == 0.7
    assert "concise" in response.json()["acting_traits"]

    # Learned means "behaviour adapts", so the check that matters is the one
    # against what the model is actually handed.
    client.post("/chat", json={"prompt": "hi"})
    assert "concise" in adapter.seen[-1][0].content


def test_promoting_twice_raises_the_strength_rather_than_repeating_it(
    client, candidate
) -> None:
    """ "You are concise, concise." is the failure this avoids."""
    client.post(
        "/personality/traits", json={"memory_id": candidate.id, "trait": "concise"}
    )
    body = client.post(
        "/personality/traits",
        json={"memory_id": candidate.id, "trait": "concise", "strength": 0.95},
    ).json()
    assert body["profile"]["traits"]["concise"] == 0.95
    assert body["acting_traits"].count("very concise") == 1


def test_the_promotion_survives_a_restart(
    tmp_path, adapter, memory, tools, planner, speech, diary
) -> None:
    """A trait that lived only in process memory would be a character Kai
    forgets, which is the opposite of what this ladder is for.

    Its own app rather than the shared `client`, because the shared
    personality fixture has no file to be written to - and a route that saves
    only when there is somewhere to save is worth testing against somewhere.
    """
    from fastapi.testclient import TestClient

    from kai.backend import create_app
    from kai.brain import Brain
    from kai.config import load_config
    from kai.personality import Personality, Profile

    path = tmp_path / "personality.toml"
    app = create_app(
        config=load_config(environ={"KAI_BRAIN_PROVIDER": "echo"}),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=Personality(Profile(), path),
        planner=planner,
        speech=speech,
        diary=diary,
    )
    with TestClient(app) as client:
        record = remembered(client, memory)
        response = client.post(
            "/personality/traits", json={"memory_id": record.id, "trait": "concise"}
        )
        assert response.status_code == 200, response.text

    reloaded = Personality.load(path).profile
    assert {t.name: t.strength for t in reloaded.traits}["concise"] == 0.7


# -- what it refuses ----------------------------------------------------------


def test_an_unconfirmed_preference_is_refused(client, memory) -> None:
    """Gate one. A preference not trusted with a single reply is not trusted
    with every reply."""
    record = remembered(client, memory, confirm=False)
    response = client.post(
        "/personality/traits", json={"memory_id": record.id, "trait": "concise"}
    )
    assert response.status_code == 409
    assert "has not been agreed to" in response.json()["detail"]


def test_one_conversation_cannot_promote_anything(client, memory) -> None:
    """Gate two, and the sentence it comes from: *no single conversation may
    permanently redefine Kai*."""
    record = remembered(client, memory, sources=1)
    response = client.post(
        "/personality/traits", json={"memory_id": record.id, "trait": "concise"}
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert f"{EVIDENCE_TO_PROMOTE} distinct" in detail
    assert "no one conversation decides this" in detail


def test_a_fact_cannot_become_a_trait(client, memory) -> None:
    """A recollection is not a character. Being reminded of one often does not
    change that."""
    record = remembered(client, memory, kind=Kind.FACT, sources=5)
    response = client.post(
        "/personality/traits", json={"memory_id": record.id, "trait": "informed"}
    )
    assert response.status_code == 409
    assert "only a preference" in response.json()["detail"]


def test_a_missing_memory_is_a_404(client) -> None:
    response = client.post(
        "/personality/traits", json={"memory_id": 9999, "trait": "concise"}
    )
    assert response.status_code == 404


def test_a_strength_outside_the_range_is_refused(client, candidate) -> None:
    response = client.post(
        "/personality/traits",
        json={"memory_id": candidate.id, "trait": "concise", "strength": 2.0},
    )
    assert response.status_code == 422


def test_the_gate_is_not_the_only_door_and_that_is_deliberate(client) -> None:
    """`PUT /personality` still writes any trait by hand.

    A person editing their own assistant directly is not the thing this gate
    exists to stop - it stops *Kai* changing itself off the back of one
    conversation. Asserted so that nobody later "fixes" the inconsistency by
    locking a person out of their own personality file.
    """
    response = client.put(
        "/personality", json={"name": "Kai", "traits": {"whimsical": 0.9}}
    )
    assert response.status_code == 200
    assert response.json()["acting_traits"] == ["very whimsical"]


# -- the console says so ------------------------------------------------------


def test_the_console_counts_candidates_without_naming_them(client, candidate) -> None:
    """Same rule the noticed section is bound by: how many is status, what they
    say is a memory, and the diary cookie may read this page."""
    body = client.get("/console", headers={"Accept": "text/html"}).text
    assert "Ready to become part of who Kai is" in body
    assert "1 preference you have agreed to keep coming up" in body
    assert PREFERENCE not in body


def test_the_console_says_so_when_there_are_none(client) -> None:
    body = client.get("/console", headers={"Accept": "text/html"}).text
    assert "Nothing has been noticed often enough yet" in body


# -- the self-check -----------------------------------------------------------


def test_the_check_notices_a_count_that_drifted(memory) -> None:
    """It has to be able to fail. The number gates what becomes permanent, and
    nothing about a wrong integer looks wrong."""
    from kai.observability.checks import Verdict, _evidence_matches_its_rows

    record = memory.store(PREFERENCE, kind=Kind.PREFERENCE, source="conversation:1")
    assert _evidence_matches_its_rows({"memory": memory}).verdict is Verdict.PASS

    with memory._store._write() as connection:
        connection.execute(
            "UPDATE memories SET evidence = 9 WHERE id = ?", (record.id,)
        )
    outcome = _evidence_matches_its_rows({"memory": memory})
    assert outcome.verdict is Verdict.FAIL
    assert "says 9 and has 1" in outcome.observed
