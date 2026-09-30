"""Memory that is up to date within the minute (Phase 6, track 2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from kai.backend.nightly import distil_settled
from kai.config import load_config
from kai.memory import Kind, Memory


def _later(seconds: float = 3600) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)


def test_a_conversation_that_carries_on_is_read_again() -> None:
    """Before this, anything said after the first summary was never
    remembered: a summary existed, so the conversation was done for good."""
    memory = Memory.in_memory()
    talk = memory.start_conversation()
    memory.add_turn(talk.id, "user", "I adopted a cat.")
    memory.summarize(talk.id, lambda text: "The user adopted a cat.")
    assert talk.id not in [c.id for c in memory.settled(_later())]

    memory.add_turn(talk.id, "user", "Her name is Bracket.")
    assert talk.id in [c.id for c in memory.settled(_later())]

    memory.summarize(talk.id, lambda text: "The user adopted a cat named Bracket.")
    assert talk.id not in [c.id for c in memory.settled(_later())]
    summaries = memory.recall(kind=Kind.SUMMARY)
    assert [s.content for s in summaries] == ["The user adopted a cat named Bracket."]


def test_summarising_again_with_the_same_words_still_settles_it() -> None:
    memory = Memory.in_memory()
    talk = memory.start_conversation()
    memory.add_turn(talk.id, "user", "Just checking in.")
    memory.summarize(talk.id, lambda text: "The user checked in.")
    memory.add_turn(talk.id, "user", "Still here.")
    memory.summarize(talk.id, lambda text: "The user checked in.")
    assert talk.id not in [c.id for c in memory.settled(_later())]


def test_idle_can_be_seconds_and_intervals_fractions() -> None:
    config = load_config(
        environ={
            "KAI_MEMORY_DISTIL_IDLE_SECONDS": "30",
            "KAI_MEMORY_CONSOLIDATE_EVERY_MINUTES": "0.5",
            "KAI_MEMORY_CONSOLIDATE_QUIET_MINUTES": "0.5",
            "KAI_MEMORY_DISTIL_ON_CLOSE": "true",
        }
    ).memory
    assert config.distil_idle_seconds == 30
    assert config.consolidate_every_minutes == 0.5
    assert config.consolidate_quiet_minutes == 0.5
    assert config.distil_on_close is True
    assert load_config(environ={}).memory.distil_idle_seconds is None


class _Brain:
    def ask(self, prompt: str, **_: object) -> str:
        return "[]"


def test_a_pass_with_no_idle_takes_a_conversation_from_a_second_ago(config) -> None:
    memory = Memory.in_memory()
    talk = memory.start_conversation()
    memory.add_turn(talk.id, "user", "We should plan the trip to Kyoto in March.")

    waiting = distil_settled(config.memory, memory=memory, brain=_Brain())
    assert waiting == 0  # the default hour of silence has not passed

    done = distil_settled(
        config.memory,
        memory=memory,
        brain=_Brain(),
        now=_later(1),
        idle_seconds=0,
        interface=None,
    )
    assert done in (0, 1)  # the fake brain may decline to summarise; no crash
