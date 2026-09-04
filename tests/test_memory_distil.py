"""Automatic memory: deciding what a finished conversation was worth keeping.

No model anywhere in here. The distiller is a callable the caller supplies, so
every test below is a lambda returning the JSON a model would have returned -
which is the whole reason the boundary is drawn where it is.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from kai.config import MemoryConfig, load_config
from kai.memory import Kind, Memory


@pytest.fixture
def memory():
    m = Memory.in_memory()
    yield m
    m.close()


def distiller_returning(payload):
    """A `Distiller` answering with `payload`, recording what it was asked."""
    seen: list[str] = []

    def distil(prompt: str) -> str:
        seen.append(prompt)
        return payload if isinstance(payload, str) else json.dumps(payload)

    distil.seen = seen  # type: ignore[attr-defined]
    return distil


def conversation_with(memory: Memory, *turns: tuple[str, str]) -> int:
    conversation_id = memory.start_conversation().id
    for role, content in turns:
        memory.add_turn(conversation_id, role, content)
    return conversation_id


A_CONVERSATION = (
    ("user", "I have an RTX 3080 in an eGPU enclosure"),
    ("assistant", "Noted. What is it attached to?"),
    ("user", "the mini PC. And keep answers short, I do not need the preamble"),
)

PROPOSALS = [
    {
        "kind": "fact",
        "content": "Has an RTX 3080 in an eGPU enclosure on the mini PC",
        "subject": "hardware",
        "importance": 4,
    },
    {
        "kind": "preference",
        "content": "Prefers short answers without preamble",
        "subject": "style",
        "importance": 5,
    },
]


# -- what survives ------------------------------------------------------------


def test_a_conversation_becomes_memories(memory) -> None:
    """The gap this closes: nothing used to decide what was worth keeping."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)

    kept = memory.distil(conversation_id, distiller_returning(PROPOSALS))

    assert [record.kind for record in kept] == [Kind.PREFERENCE, Kind.FACT]
    assert kept[0].content == "Prefers short answers without preamble"
    assert kept[0].importance == 5
    assert kept[0].subject == "style"


def test_the_transcript_is_what_the_distiller_sees(memory) -> None:
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    distiller = distiller_returning(PROPOSALS)

    memory.distil(conversation_id, distiller)

    asked = distiller.seen[0]
    assert "user: I have an RTX 3080 in an eGPU enclosure" in asked
    assert "assistant: Noted. What is it attached to?" in asked


def test_every_memory_is_attributed_to_its_conversation(memory) -> None:
    """Provenance is what makes a bad distillation run undoable."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)

    kept = memory.distil(conversation_id, distiller_returning(PROPOSALS))

    assert all(r.source == f"conversation:{conversation_id}" for r in kept)


def test_only_the_most_important_survive_the_limit(memory) -> None:
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    many = [
        {"kind": "fact", "content": f"Fact number {n}", "importance": n}
        for n in range(1, 6)
    ]

    kept = memory.distil(conversation_id, distiller_returning(many), limit=2)

    assert [record.content for record in kept] == ["Fact number 5", "Fact number 4"]


def test_distilling_twice_does_not_duplicate(memory) -> None:
    """`store()` collapses identical content, so a retry is safe."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    distiller = distiller_returning(PROPOSALS)

    first = memory.distil(conversation_id, distiller)
    second = memory.distil(conversation_id, distiller)

    assert [r.id for r in first] == [r.id for r in second]
    assert memory.count() == 2


def test_an_empty_conversation_is_an_error_not_a_silent_nothing(memory) -> None:
    conversation_id = memory.start_conversation().id
    with pytest.raises(ValueError):
        memory.distil(conversation_id, distiller_returning(PROPOSALS))


# -- what the parser refuses --------------------------------------------------


def test_prose_around_the_json_is_tolerated(memory) -> None:
    """Models told to reply with JSON only still explain themselves first."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    wrapped = (
        "Here is what I found:\n"
        f"```json\n{json.dumps(PROPOSALS)}\n```\n"
        "Hope that helps."
    )

    kept = memory.distil(conversation_id, distiller_returning(wrapped))

    assert len(kept) == 2


@pytest.mark.parametrize(
    "reply",
    [
        "I could not find anything worth remembering.",
        "[]",
        "[{not json at all}]",
        '{"kind": "fact", "content": "not a list"}',
        "",
    ],
)
def test_an_unusable_reply_keeps_nothing_and_raises_nothing(memory, reply) -> None:
    """A background job must not be takeable down by a model having a bad day."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)

    assert memory.distil(conversation_id, distiller_returning(reply)) == []
    assert memory.count() == 0


def test_an_unknown_kind_is_dropped_rather_than_guessed_at(memory) -> None:
    """A memory filed under the wrong kind is recalled at the wrong times."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    mixed = [
        {"kind": "vibe", "content": "Seemed cheerful", "importance": 3},
        {"kind": "fact", "content": "Runs Ubuntu 26.04", "importance": 3},
    ]

    kept = memory.distil(conversation_id, distiller_returning(mixed))

    assert [record.content for record in kept] == ["Runs Ubuntu 26.04"]


def test_the_model_may_not_propose_a_summary(memory) -> None:
    """Summaries are written from the whole transcript by `summarize()`."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    sneaky = [{"kind": "summary", "content": "They talked about a GPU"}]

    assert memory.distil(conversation_id, distiller_returning(sneaky)) == []


def test_a_nonsense_importance_does_not_raise(memory) -> None:
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    odd = [
        {"kind": "fact", "content": "Runs Ubuntu", "importance": "very"},
        {"kind": "fact", "content": "Has 32 GB of RAM", "importance": 99},
    ]

    kept = memory.distil(conversation_id, distiller_returning(odd))

    assert sorted(record.importance for record in kept) == [1, 5]


def test_content_too_short_to_be_worth_storing_is_dropped(memory) -> None:
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    thin = [
        {"kind": "fact", "content": "ok", "importance": 3},
        {"kind": "fact", "content": "Runs Ubuntu 26.04", "importance": 3},
    ]

    kept = memory.distil(conversation_id, distiller_returning(thin))

    assert [record.content for record in kept] == ["Runs Ubuntu 26.04"]


# -- deciding a conversation is over ------------------------------------------


def test_a_quiet_conversation_is_settled(memory) -> None:
    conversation_with(memory, *A_CONVERSATION)
    later = datetime.now(UTC) + timedelta(hours=2)

    assert [c.turn_count for c in memory.settled(later)] == [3]


def test_a_conversation_still_being_had_is_not(memory) -> None:
    """The cutoff is the only signal that a conversation has ended."""
    conversation_with(memory, *A_CONVERSATION)

    assert memory.settled(datetime.now(UTC) - timedelta(hours=1)) == []


def test_an_empty_conversation_is_never_settled(memory) -> None:
    """There is nothing to distil out of silence."""
    memory.start_conversation()

    assert memory.settled(datetime.now(UTC) + timedelta(hours=2)) == []


def test_a_summarised_conversation_is_not_offered_again(memory) -> None:
    """Otherwise every conversation is distilled again every single night."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    later = datetime.now(UTC) + timedelta(hours=2)
    assert memory.settled(later)

    memory.summarize(conversation_id, lambda text: "They discussed a GPU")

    assert memory.settled(later) == []


def test_a_run_that_failed_before_summarising_is_retried(memory) -> None:
    """Memories alone do not mark it done - the summary does. A crash between
    the two halves must leave the conversation owed, not half-finished."""
    conversation_id = conversation_with(memory, *A_CONVERSATION)
    memory.distil(conversation_id, distiller_returning(PROPOSALS))

    later = datetime.now(UTC) + timedelta(hours=2)
    assert [c.id for c in memory.settled(later)] == [conversation_id]


def test_settled_is_capped(memory) -> None:
    for _ in range(5):
        conversation_with(memory, ("user", "hello there"))

    later = datetime.now(UTC) + timedelta(hours=2)
    assert len(memory.settled(later, limit=2)) == 2


# -- configuration ------------------------------------------------------------


def test_distillation_is_configurable(monkeypatch) -> None:
    monkeypatch.setenv("KAI_MEMORY_DISTIL_ENABLED", "false")
    monkeypatch.setenv("KAI_MEMORY_DISTIL_IDLE_MINUTES", "30")
    monkeypatch.setenv("KAI_MEMORY_DISTIL_MAX", "3")

    config = load_config()

    assert config.memory.distil_enabled is False
    assert config.memory.distil_idle_minutes == 30
    assert config.memory.distil_max == 3


def test_distillation_is_on_by_default() -> None:
    assert isinstance(load_config().memory, MemoryConfig)
    assert load_config().memory.distil_enabled is True
