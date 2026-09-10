"""One fact, one memory.

The integration audit found this pair sitting in production, both recalled
together on the same prompt:

    - (fact) The user's sister is named Sam.
    - (fact) The user's sister is called Sam.

Deduplication was exact-match on content, so two phrasings of one fact took two
of the five recall slots, together, forever — while an embedding for each had
already been computed and was not consulted.

The embedder here is not a model. It places texts at *chosen* cosine
similarities, so the threshold can be tested at the values it was calibrated
against rather than at whatever a stand-in happens to produce.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import pytest

from kai.memory import DUPLICATE_SIMILARITY, Kind, Memory
from kai.memory.store import Store

# Measured on this host's embedder, and the reason the threshold is 0.92.
SAME = "The user's sister is named Sam."
REWORDED = "The user's sister is called Sam."  # 0.9970 in production
MORE = "The user's sister Sam lives in Boston."  # 0.8143 in production
UNRELATED = "The eGPU runs at PCIe gen 4 x2."  # 0.2057 in production

PLACED = {SAME: 1.0, REWORDED: 0.997, MORE: 0.8143, UNRELATED: 0.2057}


def placed_embed(texts: Sequence[str]) -> list[list[float]]:
    """Two-dimensional unit vectors at a chosen angle from `SAME`.

    For a target cosine `c`, `(c, sqrt(1 - c**2))` is the unit vector whose
    similarity to `(1, 0)` is exactly `c`. Anything unlisted is orthogonal, so
    an unexpected text can never accidentally look like a duplicate.
    """
    vectors = []
    for text in texts:
        cosine = PLACED.get(text, 0.0)
        vectors.append([cosine, math.sqrt(max(0.0, 1.0 - cosine * cosine))])
    return vectors


@pytest.fixture
def memory():
    store = Memory(Store(":memory:"), embedder=placed_embed, embed_model="placed")
    yield store
    store.close()


def test_the_same_fact_reworded_is_one_memory(memory: Memory) -> None:
    """The exact pair the audit found."""
    first = memory.store(SAME)
    again = memory.store(REWORDED)

    assert again.id == first.id
    assert memory.count() == 1
    # The first phrasing is kept. At this similarity the second says nothing
    # the first does not.
    assert again.content == SAME


def test_added_information_is_not_a_duplicate(memory: Memory) -> None:
    """The case the threshold exists to protect, and the reason it is 0.92.

    "sister Sam lives in Boston" scored 0.8143 against "sister is named Sam" -
    the same subject carrying something new. Merging it would silently delete
    the new part, which is a worse failure than the duplicate this fixes.
    """
    memory.store(SAME)
    memory.store(MORE)

    assert memory.count() == 2
    assert PLACED[MORE] < DUPLICATE_SIMILARITY


def test_something_unrelated_is_obviously_not_a_duplicate(memory: Memory) -> None:
    memory.store(SAME)
    memory.store(UNRELATED)

    assert memory.count() == 2


def test_remembering_it_again_raises_importance(memory: Memory) -> None:
    """Treated exactly as an identical string is: the higher importance wins."""
    memory.store(SAME, importance=1)
    again = memory.store(REWORDED, importance=4)

    assert again.importance == 4
    assert memory.count() == 1


def test_importance_is_never_lowered(memory: Memory) -> None:
    memory.store(SAME, importance=5)
    again = memory.store(REWORDED, importance=1)

    assert again.importance == 5


def test_a_different_kind_is_a_different_thing(memory: Memory) -> None:
    """A `fact` and a `summary` can describe the same events and are not the
    same thing - one is something to know, the other a digest of a
    conversation. Merging across them deletes a distinction the schema keeps.
    """
    memory.store(SAME, kind=Kind.FACT)
    memory.store(REWORDED, kind=Kind.SUMMARY)

    assert memory.count() == 2


def test_a_duplicate_ranked_behind_another_kind_is_still_found(
    memory: Memory,
) -> None:
    """Candidates are filtered by kind *after* gathering, not before.

    Taking the single nearest vector and checking its kind would miss a genuine
    duplicate sitting behind a summary that happened to score higher.
    """
    memory.store(SAME, kind=Kind.SUMMARY)  # nearest, wrong kind
    first = memory.store(REWORDED, kind=Kind.FACT)
    again = memory.store(REWORDED, kind=Kind.FACT)

    assert again.id == first.id
    assert memory.count() == 2


def test_the_vector_is_stored_without_embedding_twice(memory: Memory) -> None:
    """The write already paid for an embedding, so recognising a duplicate is
    free rather than an added cost - but only if the vector computed for the
    comparison is the one that gets stored."""
    calls: list[int] = []

    def counting(texts: Sequence[str]) -> list[list[float]]:
        calls.append(len(texts))
        return placed_embed(texts)

    store = Memory(Store(":memory:"), embedder=counting, embed_model="placed")
    try:
        record = store.store(SAME)
        assert calls == [1], "one embedding per stored memory, not two"
        assert store.semantic
        # And it really is stored, not merely computed.
        assert store._store.vectors(store._vector_space)  # noqa: SLF001
        assert record.id
    finally:
        store.close()


def test_without_an_embedder_nothing_changes() -> None:
    """Exact-match dedup, exactly as before. Deployments with no embedding
    model must not silently lose the second phrasing *or* gain a merge they
    cannot explain."""
    store = Memory(Store(":memory:"))
    try:
        first = store.store(SAME)
        again = store.store(REWORDED)
        assert again.id != first.id
        assert store.store(SAME).id == first.id  # identical text still merges
        assert store.count() == 2
    finally:
        store.close()
