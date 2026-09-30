"""Forgetting a memory forgets what was read out of it (2026-09-29).

The owner deleted "moving to UCSD" (#56) and "sister Sam" (#53). The memories
went; the edges extracted from them stayed, and that night Kai said "you're
moving to UCSD next month".
"""

from __future__ import annotations

from kai.knowledge import Kind, Knowledge, Source


def _graph() -> Knowledge:
    graph = Knowledge.in_memory()
    graph.relate(
        "user",
        "moving_to",
        "UCSD",
        source=Source.MODEL,
        memory_id=56,
        subject_kind=Kind.PERSON,
        object_kind=Kind.ORGANISATION,
    )
    graph.relate(
        "user",
        "has",
        "Sam",
        source=Source.MODEL,
        memory_id=53,
        subject_kind=Kind.PERSON,
        object_kind=Kind.PERSON,
    )
    return graph


def test_the_edges_from_a_forgotten_memory_go() -> None:
    graph = _graph()
    assert graph.forget_memory(56) == 1
    assert graph.one("UCSD") is None
    # The other memory's edge, and the entity it still uses, stay.
    user = graph.one("user")
    assert user is not None
    assert [r.memory_id for r in graph.relations(user.id)] == [53]


def test_an_entity_a_person_described_is_kept() -> None:
    graph = _graph()
    graph.add("Kaiwen", Kind.PERSON, note="Kai's owner.")
    graph.relate("Kaiwen", "studies_at", "UCSD", source=Source.MODEL, memory_id=60)
    graph.forget_memory(60)
    assert graph.one("Kaiwen") is not None
    # UCSD still has the edge from #56.
    assert graph.one("UCSD") is not None


def test_forgetting_a_memory_with_nothing_extracted_is_a_no_op() -> None:
    graph = _graph()
    assert graph.forget_memory(999) == 0
    assert graph.one("UCSD") is not None
