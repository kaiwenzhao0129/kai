"""The nightly pass: what it distils, in what order, and what it survives.

`distil_settled` is composition and nothing else - it decides *which*
conversations are finished and hands each one to a model. So the model here is
a list of canned replies, and every test is about the choosing.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, time, timedelta

import pytest

from kai.backend import nightly
from kai.config import MemoryConfig
from kai.memory import Kind, Memory

PROPOSALS = json.dumps(
    [
        {
            "kind": "preference",
            "content": "Prefers short answers without preamble",
            "importance": 5,
        }
    ]
)


class ScriptedBrain:
    """Answers with the next line of a script. `ask` is all that is used."""

    def __init__(self, *replies: str, raises_on: int | None = None):
        self.replies = list(replies)
        self.raises_on = raises_on
        self.asked: list[str] = []
        self.model = "fake-model"

    def ask(self, prompt: str, *, system=None, history=()) -> str:
        self.asked.append(prompt)
        if self.raises_on is not None and len(self.asked) == self.raises_on:
            raise RuntimeError("the model fell over")
        return self.replies[(len(self.asked) - 1) % len(self.replies)]


def settings(**overrides) -> MemoryConfig:
    return MemoryConfig(
        path=":memory:",
        **{
            "distil_enabled": True,
            "distil_idle_minutes": 60,
            "distil_max": 5,
            **overrides,
        },
    )


@pytest.fixture
def memory():
    m = Memory.in_memory()
    yield m
    m.close()


def a_conversation(memory: Memory) -> int:
    conversation_id = memory.start_conversation().id
    memory.add_turn(conversation_id, "user", "keep answers short please")
    memory.add_turn(conversation_id, "assistant", "understood")
    return conversation_id


LATER = timedelta(hours=2)


def test_a_finished_conversation_is_read_back(memory) -> None:
    a_conversation(memory)
    brain = ScriptedBrain(PROPOSALS, "They asked for shorter answers.")

    done = nightly.distil_settled(
        settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
    )

    assert done == 1
    kept = memory.recall(kind=Kind.PREFERENCE)
    assert [record.content for record in kept] == [
        "Prefers short answers without preamble"
    ]


def test_the_summary_is_written_too(memory) -> None:
    conversation_id = a_conversation(memory)
    brain = ScriptedBrain(PROPOSALS, "They asked for shorter answers.")

    nightly.distil_settled(
        settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
    )

    summaries = memory.recall(kind=Kind.SUMMARY)
    assert [record.content for record in summaries] == [
        "They asked for shorter answers."
    ]
    assert summaries[0].source == f"conversation:{conversation_id}"


def test_a_conversation_is_never_distilled_twice(memory) -> None:
    """The summary is the mark. Without it every night re-reads everything."""
    a_conversation(memory)
    brain = ScriptedBrain(PROPOSALS, "They asked for shorter answers.")
    when = datetime.now(UTC) + LATER

    assert nightly.distil_settled(settings(), memory=memory, brain=brain, now=when) == 1
    assert nightly.distil_settled(settings(), memory=memory, brain=brain, now=when) == 0


def test_a_conversation_still_going_is_left_alone(memory) -> None:
    a_conversation(memory)
    brain = ScriptedBrain(PROPOSALS, "a summary")

    done = nightly.distil_settled(settings(), memory=memory, brain=brain, now=None)

    assert done == 0
    assert brain.asked == [], "a live conversation should not reach the model"


def test_the_idle_window_is_what_decides(memory) -> None:
    a_conversation(memory)
    brain = ScriptedBrain(PROPOSALS, "a summary")

    done = nightly.distil_settled(
        settings(distil_idle_minutes=1),
        memory=memory,
        brain=brain,
        now=datetime.now(UTC) + timedelta(minutes=5),
    )

    assert done == 1


def test_disabled_means_the_model_is_never_asked(memory) -> None:
    a_conversation(memory)
    brain = ScriptedBrain(PROPOSALS, "a summary")

    done = nightly.distil_settled(
        settings(distil_enabled=False),
        memory=memory,
        brain=brain,
        now=datetime.now(UTC) + LATER,
    )

    assert done == 0
    assert brain.asked == []


def test_one_bad_conversation_does_not_stop_the_rest(memory) -> None:
    """A model can refuse one transcript and be fine with the next."""
    a_conversation(memory)
    a_conversation(memory)
    brain = ScriptedBrain(PROPOSALS, "a summary", raises_on=1)

    done = nightly.distil_settled(
        settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
    )

    assert done == 1, "the second conversation should still have been distilled"


def test_a_failed_run_is_owed_again_tomorrow(memory) -> None:
    a_conversation(memory)
    when = datetime.now(UTC) + LATER
    nightly.distil_settled(
        settings(),
        memory=memory,
        brain=ScriptedBrain(PROPOSALS, "a summary", raises_on=1),
        now=when,
    )

    done = nightly.distil_settled(
        settings(),
        memory=memory,
        brain=ScriptedBrain(PROPOSALS, "a summary"),
        now=when,
    )

    assert done == 1


def test_nothing_to_do_asks_nothing(memory) -> None:
    brain = ScriptedBrain(PROPOSALS)

    assert (
        nightly.distil_settled(
            settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
        )
        == 0
    )
    assert brain.asked == []


# -- the thread ---------------------------------------------------------------


def test_no_thread_starts_when_both_jobs_are_off(memory, diary, personality) -> None:
    """The switch used to be the diary's alone, which would now silently
    disable distillation for anyone who had turned the diary off."""
    from kai.config import DiaryConfig

    stop = nightly.start(
        DiaryConfig(enabled=False, write_at=time(0, 30), max_words=400),
        settings(distil_enabled=False),
        diary=diary,
        memory=memory,
        brain=ScriptedBrain("a summary"),
        personality=personality,
    )

    assert stop is None


def test_the_thread_starts_for_distillation_alone(memory, diary, personality) -> None:
    from kai.config import DiaryConfig

    stop = nightly.start(
        DiaryConfig(enabled=False, write_at=time(0, 30), max_words=400),
        settings(),
        diary=diary,
        memory=memory,
        brain=ScriptedBrain(PROPOSALS, "a summary"),
        personality=personality,
    )

    assert stop is not None
    stop.set()
