"""Kai proposes; a person confirms.

`specs/phase-4.md` is explicit: **no single conversation may permanently
redefine Kai.** Distillation already proposes `preference` memories from
transcripts, and a preference shapes *every* reply — so without a rung between
those two facts, one passing remark silently becomes a standing rule.

The ladder is `observed → confirmed`. Nothing inferred is hidden: it is stored,
recalled and searchable like any other memory. What it is not is **acting**.
"""

from __future__ import annotations

import sqlite3

import pytest

from kai.backend.context import ContextBuilder
from kai.errors import MemoryNotFoundError
from kai.memory import Kind, Memory
from kai.memory.store import Store


@pytest.fixture
def memory() -> Memory:
    m = Memory.in_memory()
    yield m
    m.close()


# -- the gate ------------------------------------------------------------------


def test_an_inferred_preference_does_not_shape_replies(memory: Memory) -> None:
    """The safety property, stated as a test."""
    memory.store("Prefers blunt answers", kind=Kind.PREFERENCE, inferred=True)

    block, _, _ = ContextBuilder(memory=memory).recall("anything at all")

    assert block is None or "Prefers blunt answers" not in block


def test_but_it_is_not_hidden(memory: Memory) -> None:
    """Gating it is not the same as concealing it. It is an ordinary memory."""
    memory.store("Prefers blunt answers", kind=Kind.PREFERENCE, inferred=True)

    assert memory.search("blunt")
    assert any(r.content == "Prefers blunt answers" for r in memory.recall(limit=10))


def test_it_is_listed_as_something_to_agree_to(memory: Memory) -> None:
    memory.store("Prefers blunt answers", kind=Kind.PREFERENCE, inferred=True)

    waiting = memory.observed(kind=Kind.PREFERENCE)

    assert [r.content for r in waiting] == ["Prefers blunt answers"]
    assert waiting[0].confirmed is False


def test_confirming_lets_it_act(memory: Memory) -> None:
    """The whole point of the rung."""
    record = memory.store("Prefers blunt answers", kind=Kind.PREFERENCE, inferred=True)

    memory.confirm(record.id)
    block, _, _ = ContextBuilder(memory=memory).recall("anything at all")

    assert block is not None
    assert "Prefers blunt answers" in block


def test_what_a_person_states_acts_at_once(memory: Memory) -> None:
    """Confirmation is for what Kai *inferred*. Somebody typing a preference
    has already said it; asking them to agree to their own sentence would be
    ceremony, not consent."""
    memory.store("Prefers blunt answers", kind=Kind.PREFERENCE)

    block, _, _ = ContextBuilder(memory=memory).recall("anything at all")

    assert block is not None
    assert "Prefers blunt answers" in block
    assert memory.observed() == []


# -- how it behaves under repetition -------------------------------------------


def test_confirming_twice_keeps_the_first_moment(memory: Memory) -> None:
    """When somebody first agreed is the interesting fact. Re-agreeing is not
    an event."""
    record = memory.store("Prefers blunt answers", kind=Kind.PREFERENCE, inferred=True)

    first = memory.confirm(record.id).confirmed_at
    again = memory.confirm(record.id).confirmed_at

    assert first is not None
    assert again == first


def test_inferring_it_again_does_not_un_confirm_it(memory: Memory) -> None:
    """A preference a person agreed to must not lapse because the model
    happened to work it out again on Thursday."""
    record = memory.store("Prefers blunt answers", kind=Kind.PREFERENCE, inferred=True)
    memory.confirm(record.id)

    memory.store("Prefers blunt answers", kind=Kind.PREFERENCE, inferred=True)

    assert memory.get(record.id).confirmed is True
    assert memory.observed() == []


def test_confirming_something_that_is_not_there(memory: Memory) -> None:
    with pytest.raises(MemoryNotFoundError):
        memory.confirm(99999)


def test_an_unconfirmed_guess_cannot_push_out_a_standing_rule(
    memory: Memory,
) -> None:
    """`recall` orders by importance, so taking the top few and *then* dropping
    the unconfirmed ones would let guesses crowd out agreed rules. They are
    filtered before the budget is applied."""
    memory.store("Prefers answers in bullet points", kind=Kind.PREFERENCE, importance=1)
    for i in range(12):
        memory.store(
            f"Prefers guessed approach number {i} for things",
            kind=Kind.PREFERENCE,
            importance=5,
            inferred=True,
        )

    block, _, _ = ContextBuilder(memory=memory).recall("anything")

    assert block is not None
    assert "Prefers answers in bullet points" in block
    assert "guessed approach" not in block


# -- what distillation does ----------------------------------------------------


def test_distillation_proposes_rather_than_decides(memory: Memory) -> None:
    """The path this whole file exists for: a transcript becoming a rule."""
    import json

    conversation = memory.start_conversation().id
    memory.add_turn(conversation, "user", "stop giving me preambles, just answer")
    memory.add_turn(conversation, "assistant", "understood")

    proposals = json.dumps(
        [
            {
                "kind": "preference",
                "content": "Prefers answers with no preamble",
                "importance": 5,
            }
        ]
    )
    memory.distil(conversation, lambda prompt: proposals)

    waiting = memory.observed(kind=Kind.PREFERENCE)
    assert [r.content for r in waiting] == ["Prefers answers with no preamble"]

    block, _, _ = ContextBuilder(memory=memory).recall("what is the capital of Peru?")
    assert block is None or "no preamble" not in block


# -- the migration -------------------------------------------------------------


def test_memories_that_predate_the_column_are_confirmed(tmp_path) -> None:
    """Everything stored before the distinction existed was stored by a person
    or by a caller acting for one, so silently gating it would change what Kai
    already does on somebody's machine."""
    path = tmp_path / "old.db"
    store = Store(path)
    store.add_memory(Kind.PREFERENCE, "Prefers short answers", None, 5, "api")
    store.close()

    # A complete database of the previous shape: everything the current schema
    # builds, minus the column. `DROP COLUMN` re-parses the stored CREATE text,
    # which is why the explanation for `confirmed_at` lives above the statement
    # rather than inside it - an inline comment fails here with "incomplete
    # input", and this test is how that was found.
    raw = sqlite3.connect(path)
    raw.execute("ALTER TABLE memories DROP COLUMN confirmed_at")
    raw.execute("PRAGMA user_version = 3")
    raw.commit()
    raw.close()

    reopened = Memory(Store(path))
    try:
        assert reopened.observed() == []
        assert all(r.confirmed for r in reopened.recall(limit=10))
    finally:
        reopened.close()


# -- visible to a caller -------------------------------------------------------


def test_confirmation_state_crosses_the_api(client) -> None:
    """It gates behaviour and was invisible over HTTP.

    Without it a client cannot tell a preference that shapes every reply from
    one that is merely stored - including `/memory/observed`, whose whole
    purpose is to list the unconfirmed ones. Found by a verification sweep that
    read the field, got `None` for everything, and went looking for the
    inconsistency that was not there.
    """
    stated = client.post(
        "/memory/store",
        json={"content": "Prefers metric units", "kind": "preference"},
    ).json()
    assert stated["confirmed_at"] is not None

    inferred = client.app.state.memory.store(
        "Prefers imperial units on Tuesdays",
        kind=Kind.PREFERENCE,
        inferred=True,
    )

    waiting = client.get("/memory/observed").json()
    assert [r["id"] for r in waiting] == [inferred.id]
    assert waiting[0]["confirmed_at"] is None

    agreed = client.post(f"/memory/{inferred.id}/confirm").json()
    assert agreed["confirmed_at"] is not None
