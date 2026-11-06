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


def test_paused_automatic_learning_leaves_conversation_untouched(memory) -> None:
    conversation_id = a_conversation(memory)
    memory.set_automatic_learning_enabled(False)
    brain = ScriptedBrain(PROPOSALS, "They asked for shorter answers.")

    done = nightly.distil_settled(
        settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
    )

    assert done == 0
    assert brain.asked == []
    assert memory.recall() == []
    assert memory.history(conversation_id)


def test_resuming_automatic_learning_processes_waiting_conversations(memory) -> None:
    a_conversation(memory)
    memory.set_automatic_learning_enabled(False)
    brain = ScriptedBrain(PROPOSALS, "They asked for shorter answers.")
    assert (
        nightly.distil_settled(
            settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
        )
        == 0
    )

    memory.set_automatic_learning_enabled(True)
    assert (
        nightly.distil_settled(
            settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
        )
        == 1
    )


def test_pause_during_model_generation_prevents_memory_writes(memory) -> None:
    conversation_id = a_conversation(memory)

    class PausingBrain(ScriptedBrain):
        def ask(self, prompt: str, *, system=None, history=()) -> str:
            self.asked.append(prompt)
            memory.set_automatic_learning_enabled(False)
            return PROPOSALS

    brain = PausingBrain()
    done = nightly.distil_settled(
        settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
    )

    assert done == 0
    assert memory.recall() == []
    assert memory.settled(datetime.now(UTC) + LATER, limit=10)[0].id == conversation_id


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


# -- what Kai keeps becomes what Kai knows -------------------------------------

FACTS = json.dumps(
    [
        {
            "kind": "fact",
            "content": "The eGPU is an enclosure running an RTX 3080.",
            "importance": 4,
        },
        {
            "kind": "summary",
            "content": "The user greeted Kai and asked how it was.",
            "importance": 1,
        },
        {
            "kind": "preference",
            "content": "Prefers short answers without preamble",
            "importance": 5,
        },
    ]
)

EXTRACTED = json.dumps(
    [
        {
            "subject": "eGPU",
            "predicate": "runs",
            "object": "RTX 3080",
            "subject_kind": "thing",
            "object_kind": "thing",
        }
    ]
)


@pytest.fixture
def graph():
    from kai.knowledge import Knowledge

    g = Knowledge.in_memory()
    yield g
    g.close()


def test_a_fact_becomes_a_relation(memory, graph) -> None:
    """`knowledge.learn` has existed since Module 15 with a `memory_id`
    parameter, and nothing ever called it - so every turn asked an empty graph
    for context."""
    a_conversation(memory)
    brain = ScriptedBrain(FACTS, EXTRACTED, "a summary")

    nightly.distil_settled(
        settings(),
        memory=memory,
        brain=brain,
        now=datetime.now(UTC) + LATER,
        knowledge=graph,
    )

    entities, relations = graph.size
    assert relations == 1
    assert entities == 2


def test_a_summary_does_not(memory, graph) -> None:
    """The reason `LEARNABLE` exists.

    Measured against the live model, "The user greeted Kai, the local-first
    personal assistant" extracts as `The user --greeted--> Kai`: true, useless
    and permanent. A graph of those is the "pile of confident guesses with a
    diagram" `docs/knowledge.md` warns about, and an empty graph is better.
    """
    a_conversation(memory)
    brain = ScriptedBrain(FACTS, EXTRACTED, "a summary")

    nightly.distil_settled(
        settings(),
        memory=memory,
        brain=brain,
        now=datetime.now(UTC) + LATER,
        knowledge=graph,
    )

    subjects = {r.subject for r in graph.relations(graph.list()[0].id)}
    assert "The user" not in subjects


def test_a_preference_is_not_the_world(memory, graph) -> None:
    """How Kai should behave is personality's material, not the graph's."""
    from kai.backend.nightly import LEARNABLE

    assert Kind.PREFERENCE not in LEARNABLE
    assert Kind.SUMMARY not in LEARNABLE
    assert Kind.FACT in LEARNABLE


def test_extraction_failing_costs_neither_the_memories_nor_the_summary(
    memory, graph
) -> None:
    """A model call can fail for one conversation and be fine for the next. It
    must not take the summary with it - the summary is the mark that says the
    conversation is done."""

    class Exploding:
        def learn(self, *args, **kwargs):
            raise RuntimeError("the extractor fell over")

    conversation_id = a_conversation(memory)
    brain = ScriptedBrain(FACTS, "a summary")

    done = nightly.distil_settled(
        settings(),
        memory=memory,
        brain=brain,
        now=datetime.now(UTC) + LATER,
        knowledge=Exploding(),
    )

    assert done == 1
    assert memory.count() >= 1
    # The summary is what marks the conversation done, and it survived.
    assert any(r.kind is Kind.SUMMARY for r in memory.recall(limit=20))
    assert conversation_id


def test_without_a_graph_nothing_changes(memory) -> None:
    """Deployments that build no knowledge store keep today's behaviour, and
    every existing caller passes no `knowledge` at all."""
    a_conversation(memory)
    brain = ScriptedBrain(FACTS, "a summary")

    assert (
        nightly.distil_settled(
            settings(), memory=memory, brain=brain, now=datetime.now(UTC) + LATER
        )
        == 1
    )


def test_learning_the_same_thing_twice_adds_one_edge(memory, graph) -> None:
    """Placed between the memories and the summary, so a crash re-runs all
    three. That is only safe because both writes are idempotent: `store`
    collapses identical content and a relation is INSERT OR IGNORE on
    (subject, predicate, object)."""
    from kai.backend.nightly import _learn_from

    class Record:
        kind = Kind.FACT
        content = "The eGPU is an enclosure running an RTX 3080."
        id = 1

    extractor = ScriptedBrain(EXTRACTED, EXTRACTED).ask
    _learn_from(graph, [Record()], extractor)
    _learn_from(graph, [Record()], extractor)

    assert graph.size == (2, 1)
