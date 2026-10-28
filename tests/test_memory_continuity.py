"""Module E: conversations consolidated by day, and the last ones in reach."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import pytest

from kai.backend import nightly
from kai.backend.actions import Context, consolidate_memory
from kai.backend.context import RECENT_CHARS, RECENT_PREAMBLE, ContextBuilder
from kai.config import MemoryConfig, load_config
from kai.memory import Kind, Memory


class ScriptedBrain:
    """Proposes no memories, then writes a summary: the two asks a
    conversation costs."""

    def __init__(self) -> None:
        self.replies = ["[]", "They agreed Kai keeps its answers short."]
        self.asked: list[str] = []
        self.model = "fake-model"

    def ask(self, prompt: str, *, system=None, history=()) -> str:
        self.asked.append(prompt)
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


def talk(memory: Memory, *lines: str) -> int:
    conversation_id = memory.start_conversation().id
    for i, line in enumerate(lines):
        memory.add_turn(conversation_id, "user" if i % 2 == 0 else "assistant", line)
    return conversation_id


def summarise(memory: Memory, conversation_id: int, text: str) -> None:
    memory.store(
        text, kind=Kind.SUMMARY, importance=2, source=f"conversation:{conversation_id}"
    )


# -- configuration -----------------------------------------------------------------


def test_consolidation_defaults() -> None:
    config = load_config(environ={}).memory
    assert config.consolidate_every_minutes == 15.0
    assert config.consolidate_quiet_minutes == 10.0


def test_explicit_chat_switch_reuses_turns_without_creating_a_duplicate(memory) -> None:
    day = "2026-10-27"
    first = memory.active_conversation(day)
    memory.add_turn(first.id, "user", "First chat")
    second = memory.active_conversation(day, new=True)
    memory.add_turn(second.id, "user", "Second chat")
    assert second.id != first.id
    resumed = memory.active_conversation(day, new=True, preferred_id=first.id)
    assert resumed.id == first.id
    assert [turn.content for turn in memory.history(first.id)] == ["First chat"]
    assert memory.active_conversation(day).id == first.id
    assert len(memory.conversations()) == 2


def test_older_chat_requires_explicit_selection(memory) -> None:
    yesterday = memory.active_conversation("2026-10-26")
    today = memory.active_conversation("2026-10-27")
    assert today.id != yesterday.id
    resumed = memory.active_conversation("2026-10-27", new=True,
                                         preferred_id=yesterday.id)
    assert resumed.id == yesterday.id
    assert len(memory.conversations()) == 2


def test_consolidation_can_be_left_to_the_night() -> None:
    config = load_config(environ={"KAI_MEMORY_CONSOLIDATE_EVERY_MINUTES": "0"}).memory
    assert config.consolidate_every_minutes == 0.0


# -- recent summaries --------------------------------------------------------------


def test_recent_summaries_are_newest_first_and_skip_this_conversation(memory) -> None:
    first = talk(memory, "plan the move", "sure")
    second = talk(memory, "grocery list", "ok")
    current = talk(memory, "what were we talking about?")
    summarise(memory, first, "Planned the house move for October.")
    summarise(memory, second, "Made a grocery list.")
    summarise(memory, current, "This very conversation.")

    found = memory.recent_summaries(
        since=datetime.now(UTC) - timedelta(hours=1), exclude_conversation=current
    )
    assert [r.content for r in found] == [
        "Made a grocery list.",
        "Planned the house move for October.",
    ]


def test_old_summaries_are_out_of_the_window(memory) -> None:
    summarise(memory, talk(memory, "hi"), "An old chat.")
    later = datetime.now(UTC) + timedelta(days=3)
    assert memory.recent_summaries(since=later - timedelta(hours=48)) == []


def test_last_activity_is_the_latest_turn_anywhere(memory) -> None:
    assert memory.last_activity() is None
    talk(memory, "hello")
    at = memory.last_activity()
    assert at is not None
    assert datetime.now(UTC) - at < timedelta(minutes=1)


# -- the context block -------------------------------------------------------------


def test_a_new_conversation_knows_what_the_last_one_was_about(memory) -> None:
    # Enough standing memories that relevance fills its budget without the
    # summary - as on Venus, where recall pads with the most important ones.
    for i in range(6):
        memory.store(f"Standing fact number {i} about the user.", importance=5)
    earlier = talk(memory, "help me plan the move", "of course")
    summarise(memory, earlier, "Planned the house move: boxes Friday, van Saturday.")
    now = talk(memory, "what were we just talking about?")

    block, _, degraded = ContextBuilder(memory=memory).recall(
        "what were we just talking about?", conversation_id=now
    )
    assert block is not None
    assert RECENT_PREAMBLE in block
    assert "boxes Friday, van Saturday" in block
    assert "earlier today at" in block
    assert degraded == ()


def test_greeting_with_explicit_resume_keeps_recent_summary(memory) -> None:
    earlier = talk(memory, "plan the move", "sure")
    summarise(memory, earlier, "Planned the house move: boxes Friday.")
    current = talk(memory, "hello")
    block, _, _ = ContextBuilder(memory=memory).recall(
        "Hi Kai, where did we leave off?", conversation_id=current
    )
    assert block is not None
    assert RECENT_PREAMBLE in block
    assert "boxes Friday" in block


def test_unrelated_question_does_not_import_recent_personal_summary(memory) -> None:
    earlier = talk(memory, "plan the move", "sure")
    summarise(memory, earlier, "Private plan to move house next month.")
    now = talk(memory, "How do I boil rice?")
    block, _, _ = ContextBuilder(memory=memory).recall(
        "How do I boil rice?", conversation_id=now
    )
    assert not block or "Private plan to move house" not in block


def test_the_current_conversation_is_not_its_own_recent_past(memory) -> None:
    current = talk(memory, "hello")
    summarise(memory, current, "Only this one.")
    assert ContextBuilder(memory=memory).recent(current) == ""


def test_a_summary_recalled_by_topic_is_not_repeated(memory) -> None:
    earlier = talk(memory, "tea")
    summarise(memory, earlier, "Talked about oolong tea and brewing temperatures.")
    now = talk(memory, "oolong")
    block, _, _ = ContextBuilder(memory=memory).recall(
        "oolong tea brewing temperatures", conversation_id=now
    )
    assert block is not None
    assert block.count("oolong tea and brewing temperatures") == 1


def test_long_summaries_are_trimmed(memory) -> None:
    summarise(memory, talk(memory, "x"), "word " * 200)
    line = ContextBuilder(memory=memory).recent(None)
    assert len(line) < RECENT_CHARS + 60
    assert line.endswith("…")


def test_at_most_two_are_shown(memory) -> None:
    for i in range(4):
        summarise(memory, talk(memory, f"topic {i}"), f"Conversation number {i}.")
    lines = ContextBuilder(memory=memory).recent(None).splitlines()
    assert len(lines) == 2
    assert "number 3" in lines[0]


def test_yesterday_is_said_as_yesterday(memory) -> None:
    summarise(memory, talk(memory, "x"), "Yesterday's chat.")
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    assert "yesterday at" in ContextBuilder(memory=memory).recent(None, now=tomorrow)


# -- consolidating during the day --------------------------------------------------


class Parts:
    def __init__(self, memory, brain, **memory_settings) -> None:
        config = load_config(environ={})
        from dataclasses import replace

        self.parts = {
            "memory": memory,
            "brain": brain,
            "config": replace(config, memory=replace(config.memory, **memory_settings)),
        }


def test_it_stands_aside_while_someone_is_talking(memory) -> None:
    talk(memory, "still here")
    brain = ScriptedBrain()
    result = consolidate_memory({}, Context(Parts(memory, brain).parts))
    assert result.startswith("not now")
    assert brain.asked == []


def test_it_distils_a_finished_conversation_when_kai_is_quiet(memory) -> None:
    conversation_id = talk(memory, "keep answers short please", "understood")
    brain = ScriptedBrain()
    parts = Parts(memory, brain, consolidate_quiet_minutes=0.0, distil_idle_minutes=1)
    # A conversation counts as settled only after `distil_idle_minutes`, so move
    # the clock rather than the turns.
    later = datetime.now().astimezone() + timedelta(minutes=5)
    done = nightly.distil_settled(
        parts.parts["config"].memory, memory=memory, brain=brain, now=later
    )
    assert done == 1
    summaries = memory.recall(kind=Kind.SUMMARY)
    assert [s.source for s in summaries] == [f"conversation:{conversation_id}"]


def test_the_action_reports_what_it_did(memory, monkeypatch) -> None:
    from kai.backend import memory_worker

    talk(memory, "hi", "hello")
    calls = {}

    def fake(config, **kwargs):
        calls.update(kwargs)
        return 2

    monkeypatch.setattr(memory_worker, "distil_settled", fake)
    parts = Parts(memory, ScriptedBrain(), consolidate_quiet_minutes=0.0).parts
    assert consolidate_memory({}, Context(parts)) == (
        "indexed 0 turns; distilled 2 conversations"
    )
    assert calls["limit"] == 3


def test_two_passes_never_distil_at_once(memory) -> None:
    """The nightly thread and the scheduler can both be due at midnight."""
    talk(memory, "hi", "hello")
    later = datetime.now().astimezone() + timedelta(hours=2)
    entered, release = threading.Event(), threading.Event()

    class SlowBrain(ScriptedBrain):
        def ask(self, prompt, **kwargs):
            entered.set()
            release.wait(5)
            return super().ask(prompt, **kwargs)

    results: list[int] = []
    first = threading.Thread(
        target=lambda: results.append(
            nightly.distil_settled(
                settings(), memory=memory, brain=SlowBrain(), now=later
            )
        )
    )
    first.start()
    assert entered.wait(5)
    second = nightly.distil_settled(
        settings(), memory=memory, brain=ScriptedBrain(), now=later
    )
    release.set()
    first.join(5)
    assert second == 0
    assert results == [1]


# -- the task ----------------------------------------------------------------------


def test_the_task_is_created_once_and_left_alone(tasks) -> None:
    from kai.backend.scheduler import CONSOLIDATE_TASK, ensure_consolidation

    task = ensure_consolidation(tasks, 15)
    assert task is not None
    assert task.name == CONSOLIDATE_TASK
    assert task.action == "consolidate_memory"
    assert ensure_consolidation(tasks, 15).id == task.id
    assert ensure_consolidation(tasks, 0) is None


@pytest.fixture
def tasks():
    from kai.tasks import Tasks

    built = Tasks.in_memory()
    yield built
    built.close()


def test_a_conversation_whose_summary_already_exists_is_not_owed_forever(
    memory,
) -> None:
    """Two self-check probes say the same thing, so they get the same summary,
    which `store` collapses into the first. The second must still count as
    summarised - before, it was re-read on every pass, and three of them took
    every daytime run."""
    same = "The user asked Kai to say the single word ready, and it did."
    first = talk(memory, "Say the single word: ready.", "ready")
    second = talk(memory, "Say the single word: ready.", "ready")
    later = datetime.now().astimezone() + timedelta(hours=2)

    class Same(ScriptedBrain):
        def __init__(self) -> None:
            super().__init__()
            self.replies = ["[]", same]

    assert (
        nightly.distil_settled(settings(), memory=memory, brain=Same(), now=later) == 2
    )
    summaries = memory.recall(kind=Kind.SUMMARY)
    assert len(summaries) == 1
    assert summaries[0].source == f"conversation:{first}"
    assert f"conversation:{second}" in memory.evidence_for(summaries[0].id)
    assert memory.settled(later) == []
