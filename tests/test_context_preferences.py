"""A preference is not a topic.

`context_for` promised that "a stated preference still applies to a question
that never mentions it". That was true only while the search returned fewer
results than the recall budget — which is to say, only while memory was nearly
empty. Measured:

    12 topical facts + one preference at importance 5, budget 5
    "what is in the gaming pc?"  ->  ['fact', 'fact', 'fact', 'fact', 'fact']

The preference lost to topical relevance every time, at the highest importance
there is. So it stopped competing: preferences ride in their own block, and
`Kind`'s own docstring is the argument — "a preference should surface almost
always; a decision matters when its subject comes up".
"""

from __future__ import annotations

import pytest

from kai.backend.context import PREFERENCE_LIMIT, ContextBuilder
from kai.memory import Kind, Memory


@pytest.fixture
def crowded() -> Memory:
    """One preference, and more topical facts than the recall budget."""
    memory = Memory.in_memory()
    memory.store(
        "Prefers short answers with no preamble", kind=Kind.PREFERENCE, importance=5
    )
    for i in range(12):
        memory.store(
            f"The gaming PC has component number {i} installed in slot {i}.",
            kind=Kind.FACT,
            importance=3,
        )
    yield memory
    memory.close()


def test_a_preference_survives_a_full_memory(crowded: Memory) -> None:
    """The regression. This is the exact prompt that lost it."""
    block, _, _ = ContextBuilder(memory=crowded).recall("what is in the gaming pc?")

    assert block is not None
    assert "Prefers short answers with no preamble" in block


def test_it_survives_a_question_about_nothing_related(crowded: Memory) -> None:
    block, _, _ = ContextBuilder(memory=crowded).recall("what is the capital of Peru?")

    assert block is not None
    assert "Prefers short answers" in block


def test_it_is_stated_as_a_rule_not_as_a_recollection(crowded: Memory) -> None:
    """Memories are things that were said; a preference is how to behave. The
    two are different claims and the block headers say so."""
    block, _, _ = ContextBuilder(memory=crowded).recall("anything")

    assert block is not None
    assert "How this user explicitly wants answers shaped" in block
    assert "Apply these when relevant" in block


def test_it_is_not_said_twice(crowded: Memory) -> None:
    """A preference that also matched the question would otherwise appear once
    as a rule and once as a recollection, reading as two different claims."""
    block, _, _ = ContextBuilder(memory=crowded).recall("short answers preamble")

    assert block is not None
    assert block.count("Prefers short answers with no preamble") == 1


def test_preferences_are_bounded(crowded: Memory) -> None:
    """Forty preferences would fill the window with instructions and leave no
    room for the question."""
    for i in range(PREFERENCE_LIMIT + 6):
        crowded.store(
            f"Prefers approach number {i} when explaining things",
            kind=Kind.PREFERENCE,
            importance=2,
        )

    block, _, _ = ContextBuilder(memory=crowded).recall("anything")

    assert block is not None
    # Only the preference block. Blocks are joined with a blank line, so
    # counting every "- " line after the header sweeps in the memories that
    # follow - which is what this test did first, and it reported 9.
    _, _, rest = block.partition("How this user explicitly wants answers shaped")
    listed = [
        line for line in rest.split("\n\n")[0].splitlines() if line.startswith("- ")
    ]
    assert 0 < len(listed) <= PREFERENCE_LIMIT


def test_they_do_not_eat_the_recall_budget(crowded: Memory) -> None:
    """Their own block, so they are not competing for the memories' space -
    which is the whole point of moving them."""
    block, recalled, _ = ContextBuilder(memory=crowded).recall(
        "what is in the gaming pc?"
    )

    assert block is not None
    # Five topical facts still arrive, plus the standing preference.
    assert block.count("The gaming PC has component number") == 5
    assert recalled == 6


def test_no_preferences_means_no_block(crowded: Memory) -> None:
    """A deployment that has never stated one must not pay for an empty header."""
    plain = Memory.in_memory()
    try:
        plain.store("The gaming PC has an RX 9070 XT.", kind=Kind.FACT)
        block, _, _ = ContextBuilder(memory=plain).recall("gaming pc")
        assert block is not None
        assert "How this user explicitly wants answers shaped" not in block
    finally:
        plain.close()
