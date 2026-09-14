"""Repeated evidence, and the rung it unlocks.

`specs/phase-4.md` §4 draws a ladder:

    Observation -> Candidate -> Repeated evidence -> Confidence increases
                -> Proposed change -> Kaiwen confirms -> Learned

Observation and confirmation were built. The rung between them was not, and the
seam it needed was already there and being thrown away: `store()` recognises a
memory it already holds, bumps it, and forgot that it had happened again.

The load-bearing decision here is that evidence counts **distinct sources**
rather than occasions. `Memory.distil` is idempotent only "in practice" - it
says so - so distilling one conversation twice produces near-duplicates when
the model rephrases. A naive counter would let a single conversation climb to
the promotion threshold on its own, which is the one thing `phase-4.md` says
must never happen.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import pytest

from kai.memory import EVIDENCE_TO_PROMOTE, Kind, Memory
from kai.memory.store import Store

PREFERENCE = "Prefers concise technical explanations without preamble."
REWORDED = "Wants technical answers kept short and free of preamble."

PLACED = {PREFERENCE: 1.0, REWORDED: 0.995}


def placed_embed(texts: Sequence[str]) -> list[list[float]]:
    """The same device `test_memory_duplicates.py` uses: texts placed at chosen
    cosine similarities, so the near-duplicate path can be exercised without a
    model and at the value the threshold was calibrated against."""
    out = []
    for text in texts:
        cosine = PLACED.get(text, 0.0)
        out.append([cosine, math.sqrt(max(0.0, 1.0 - cosine * cosine))])
    return out


@pytest.fixture
def memory():
    m = Memory.in_memory()
    yield m
    m.close()


@pytest.fixture
def semantic():
    m = Memory(Store(":memory:"), embedder=placed_embed, embed_model="placed")
    yield m
    m.close()


def seen_from(memory: Memory, *sources: str, content: str = PREFERENCE):
    record = None
    for source in sources:
        record = memory.store(content, kind=Kind.PREFERENCE, source=source)
    assert record is not None
    return record


# -- counting -----------------------------------------------------------------


def test_a_new_memory_has_been_observed_once(memory) -> None:
    """One is not zero. A memory exists because something produced it, and a
    count that started at zero would say the opposite of what is true."""
    assert seen_from(memory, "conversation:1").evidence == 1


def test_the_same_source_twice_is_still_one_observation(memory) -> None:
    """The whole safety property, and not hypothetical: `distil` is idempotent
    "in practice" and re-running it over one conversation is an ordinary thing
    to happen."""
    assert seen_from(memory, "conversation:1", "conversation:1").evidence == 1


def test_a_different_source_is_a_second_observation(memory) -> None:
    assert seen_from(memory, "conversation:1", "conversation:2").evidence == 2


def test_the_sources_can_be_named_not_just_counted(memory) -> None:
    """A number a person is asked to act on should be checkable."""
    record = seen_from(memory, "conversation:1", "conversation:2", "api")
    assert memory.evidence_for(record.id) == ["conversation:1", "conversation:2", "api"]


def test_unattributed_observations_collapse_to_one(memory) -> None:
    """Two repeats with no source cannot be shown to be independent, so they do
    not count as though they were. Conservative on purpose: this number decides
    what becomes permanent."""
    first = memory.store("Runs Ubuntu 26.04 on the server.", kind=Kind.FACT)
    again = memory.store("Runs Ubuntu 26.04 on the server.", kind=Kind.FACT)
    assert again.evidence == 1
    assert memory.evidence_for(first.id) == ["unknown"]


def test_a_reworded_repeat_counts_too(semantic) -> None:
    """The near-duplicate path, which is the one distillation actually takes: a
    model asked twice about the same conversation rarely writes the same
    sentence."""
    first = semantic.store(PREFERENCE, kind=Kind.PREFERENCE, source="conversation:1")
    second = semantic.store(REWORDED, kind=Kind.PREFERENCE, source="conversation:2")
    assert second.id == first.id, "the reworded one should have been recognised"
    assert second.evidence == 2
    assert semantic.evidence_for(first.id) == ["conversation:1", "conversation:2"]


def test_a_reworded_repeat_from_the_same_conversation_does_not_count(semantic) -> None:
    """The exact shape of the risk: distil conversation 1, rephrase, distil it
    again. Two near-duplicate proposals, one conversation, one piece of
    evidence."""
    semantic.store(PREFERENCE, kind=Kind.PREFERENCE, source="conversation:1")
    second = semantic.store(REWORDED, kind=Kind.PREFERENCE, source="conversation:1")
    assert second.evidence == 1


def test_the_count_is_recomputed_not_incremented(memory) -> None:
    """It is a cache of a `COUNT(*)`, so it cannot drift from the rows.

    Asserted by corrupting the column by hand and then touching the memory: an
    incrementing counter would carry the wrong number forward, a recomputed one
    repairs itself.
    """
    record = seen_from(memory, "conversation:1", "conversation:2")
    with memory._store._write() as connection:
        connection.execute(
            "UPDATE memories SET evidence = 99 WHERE id = ?", (record.id,)
        )
    assert memory.evidence_disagrees()
    again = memory.store(PREFERENCE, kind=Kind.PREFERENCE, source="conversation:3")
    assert again.evidence == 3
    assert not memory.evidence_disagrees()


# -- the migration ------------------------------------------------------------


def test_an_existing_memory_is_seeded_with_its_own_source(tmp_path) -> None:
    """A database written before this existed has memories that were certainly
    observed at least once. Seeding zero would be a lie, and a lie that the
    first touch would then "correct" downward."""
    path = tmp_path / "memory.db"
    store = Store(path)
    with store._write() as connection:
        connection.execute("PRAGMA user_version = 4")
        connection.execute("ALTER TABLE memories DROP COLUMN evidence")
        connection.execute("DELETE FROM memory_evidence")
        connection.execute(
            "INSERT INTO memories (kind, content, subject, importance, source,"
            " created_at, updated_at, confirmed_at) VALUES"
            " ('preference', ?, NULL, 3, 'conversation:7', ?, ?, ?)",
            (
                PREFERENCE,
                "2026-09-01T00:00:00Z",
                "2026-09-01T00:00:00Z",
                "2026-09-01T00:00:00Z",
            ),
        )
    store.close()

    reopened = Store(path)
    memory = Memory(reopened)
    record = memory.recall(limit=1)[0]
    assert record.evidence == 1
    assert memory.evidence_for(record.id) == ["conversation:7"]
    memory.close()


# -- candidacy ----------------------------------------------------------------


def test_enough_evidence_alone_is_not_a_candidate(memory) -> None:
    """Two gates in series. A preference not trusted with one reply is not
    trusted with every reply, however often it has been noticed."""
    for i in range(EVIDENCE_TO_PROMOTE):
        record = memory.store(
            PREFERENCE, kind=Kind.PREFERENCE, source=f"conversation:{i}", inferred=True
        )
    assert record.evidence == EVIDENCE_TO_PROMOTE
    assert not record.confirmed
    assert memory.candidates() == []


def test_confirmation_alone_is_not_a_candidate(memory) -> None:
    """And the other gate. One conversation may not decide this."""
    record = seen_from(memory, "conversation:1")
    memory.confirm(record.id)
    assert memory.candidates() == []


def test_both_gates_open_makes_a_candidate(memory) -> None:
    record = seen_from(memory, "conversation:1", "conversation:2", "conversation:3")
    memory.confirm(record.id)
    assert [r.id for r in memory.candidates()] == [record.id]


def test_a_fact_never_becomes_a_candidate(memory) -> None:
    """A fact is a recollection. Being reminded of one often does not make it
    part of a character."""
    for i in range(EVIDENCE_TO_PROMOTE + 2):
        record = memory.store(
            "The gaming PC has 24 GB of VRAM.", kind=Kind.FACT, source=f"c:{i}"
        )
    assert record.evidence > EVIDENCE_TO_PROMOTE
    assert memory.candidates() == []
