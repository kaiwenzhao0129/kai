"""Forgetting has to stick (2026-09-29).

The owner deleted "moving to UCSD" and its summaries, and within the hour the
consolidator had written them back: `settled_conversations` treats a
conversation with no summary as owed, and deleting the summary made it owed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from kai.memory import Kind, Memory


def _later() -> datetime:
    return datetime.now(UTC) + timedelta(days=1)


def test_forgetting_a_summary_does_not_put_the_conversation_back() -> None:
    memory = Memory.in_memory()
    talk = memory.start_conversation()
    memory.add_turn(talk.id, "user", "I've started packing for the move.")
    summary = memory.store(
        "The user started packing to move.",
        kind=Kind.SUMMARY,
        source=f"conversation:{talk.id}",
    )
    assert talk.id not in [c.id for c in memory.settled(_later())]

    memory.forget(summary.id)
    assert talk.id not in [c.id for c in memory.settled(_later())]


def test_a_fact_forgotten_by_its_evidence_also_sticks() -> None:
    """A memory seen in two conversations names one as `source` and the other
    as evidence. Forgetting it leaves neither owed."""
    memory = Memory.in_memory()
    first, second = memory.start_conversation(), memory.start_conversation()
    for c in (first, second):
        memory.add_turn(c.id, "user", "My sister is Sam.")
    fact = memory.store(
        "The user's sister is Sam.", kind=Kind.FACT, source=f"conversation:{first.id}"
    )
    memory.store(
        "The user's sister is Sam.", kind=Kind.FACT, source=f"conversation:{second.id}"
    )
    memory.forget(fact.id)
    owed = [c.id for c in memory.settled(_later())]
    assert first.id not in owed and second.id not in owed


def test_untouched_conversations_are_still_distilled() -> None:
    memory = Memory.in_memory()
    talk = memory.start_conversation()
    memory.add_turn(talk.id, "user", "Something new.")
    assert talk.id in [c.id for c in memory.settled(_later())]
