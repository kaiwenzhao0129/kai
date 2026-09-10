"""The mood Kai expressed, carried into the next turn.

Kai has *expressed* a mood since the marker existed: the model emits one, the
backend strips it, the device renders it. Nothing carried it back, so Kai felt
something and had forgotten it by the next sentence — the clearest missing
piece of what `specs/phase-4.md` calls dynamic state.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from kai.backend.context import ContextBuilder
from kai.personality.mood import FRESH_FOR, Mood


class Clock:
    """A hand-wound clock, so staleness is tested rather than waited for."""

    def __init__(self) -> None:
        self.now = datetime(2026, 9, 10, 12, 0).astimezone()

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


def test_nothing_is_carried_before_anything_is_felt() -> None:
    assert Mood().current is None
    assert Mood().as_context() == ""


def test_a_mood_is_current_after_it_is_felt() -> None:
    mood = Mood()
    mood.felt("happy")

    assert mood.current == "happy"
    assert "happy" in mood.as_context()


def test_a_mood_goes_stale() -> None:
    """A mood from three hours ago is a stale flag, not a mood. Someone back
    from lunch should not meet a Kai still annoyed about a tool failure."""
    clock = Clock()
    mood = Mood(now=clock)
    mood.felt("angry")

    clock.advance(FRESH_FOR - timedelta(minutes=1))
    assert mood.current == "angry"

    clock.advance(timedelta(minutes=2))
    assert mood.current is None
    assert mood.as_context() == ""


def test_neutral_clears_rather_than_sets() -> None:
    """It is the model saying it has no particular feeling. Carrying that
    forward would put an emptiness in front of the model as though it were a
    state, and cost tokens saying nothing."""
    mood = Mood()
    mood.felt("sad")
    mood.felt("neutral")

    assert mood.current is None
    assert mood.as_context() == ""


def test_the_newest_feeling_wins() -> None:
    mood = Mood()
    mood.felt("sad")
    mood.felt("happy")

    assert mood.current == "happy"


def test_it_reads_as_continuity_not_as_a_stage_direction() -> None:
    """ "You are feeling angry" is an instruction and produces a performance.
    This says what was true a moment ago and leaves the model free to have
    moved on, which is what carrying a mood forward actually means."""
    mood = Mood()
    mood.felt("relaxed")
    line = mood.as_context()

    assert line.startswith("A moment ago you were feeling")
    assert "do not mention it" in line
    assert "You are feeling" not in line


# -- reaching the model --------------------------------------------------------


def test_the_mood_reaches_the_context_block() -> None:
    mood = Mood()
    mood.felt("surprised")

    block, _, _ = ContextBuilder(mood=mood).recall("anything")

    assert block is not None
    assert "surprised" in block


def test_it_leads_the_block() -> None:
    """It colours how the rest is read. A feeling stated after a page of
    retrieved facts reads as an afterthought rather than as a state."""
    mood = Mood()
    mood.felt("happy")

    block, _, _ = ContextBuilder(mood=mood).recall("anything")

    assert block is not None
    assert block.startswith("A moment ago")


def test_no_mood_adds_nothing() -> None:
    """A turn with no current feeling must cost exactly what it used to."""
    without = ContextBuilder().recall("anything")[0]
    fresh = ContextBuilder(mood=Mood()).recall("anything")[0]

    assert without == fresh


def test_a_broken_mood_does_not_take_the_turn_down() -> None:
    """Same rule as every other source in this builder: a failure costs that
    block, not the answer."""

    class Broken:
        def as_context(self) -> str:
            raise RuntimeError("no")

    block, _, degraded = ContextBuilder(mood=Broken()).recall("anything")

    assert "mood" in " ".join(degraded)
    assert block is None
