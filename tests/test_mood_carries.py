"""The mood Kai expressed, carried into the next turn.

Kai has *expressed* a mood since the marker existed: the model emits one, the
backend strips it, the device renders it. Nothing carried it back, so Kai felt
something and had forgotten it by the next sentence — the clearest missing
piece of what `specs/phase-4.md` calls dynamic state.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from kai.backend.context import ContextBuilder
from kai.personality.mood import Mood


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


def test_a_mood_fades_rather_than_switching_off() -> None:
    """Anger halves every 45 minutes: still there after an hour, gone by the
    afternoon. Someone back from lunch should not meet a Kai still annoyed
    about a tool failure - but ten minutes later she has not forgotten it."""
    clock = Clock()
    mood = Mood(now=clock)
    mood.felt("angry")
    start = mood.strength

    clock.advance(timedelta(minutes=45))
    assert mood.current == "angry"
    assert abs(mood.strength - start / 2) < 0.01

    clock.advance(timedelta(hours=2))
    assert mood.current is None
    assert mood.as_context() == ""


def test_some_feelings_outlast_others() -> None:
    clock = Clock()
    startled, grieving = Mood(now=clock), Mood(now=clock)
    startled.felt("surprised")
    grieving.felt("sad")
    clock.advance(timedelta(minutes=40))
    assert startled.current is None
    assert grieving.current == "sad"


def test_the_same_feeling_again_adds_to_what_is_left() -> None:
    clock = Clock()
    mood = Mood(now=clock)
    mood.felt("sad")
    once = mood.strength
    clock.advance(timedelta(minutes=5))
    mood.felt("sad")
    assert mood.strength > once


def test_neutral_lets_go_of_half_not_all() -> None:
    """One even-toned sentence in a sad evening is not the end of the sadness.
    Two or three in a row are."""
    mood = Mood()
    mood.felt("sad")
    mood.felt("neutral")
    assert mood.current == "sad"

    mood.felt("neutral")
    mood.felt("neutral")
    assert mood.current is None
    assert mood.as_context() == ""


def test_neutral_alone_is_never_a_mood() -> None:
    mood = Mood()
    mood.felt("neutral")
    assert mood.current is None


def test_an_older_mood_is_worded_as_older() -> None:
    clock = Clock()
    mood = Mood(now=clock)
    mood.felt("sad")
    clock.advance(timedelta(minutes=40))
    assert "minutes ago" in mood.as_context() and "sad" in mood.as_context()
    clock.advance(timedelta(minutes=120))
    assert mood.as_context().startswith("There is still a trace")


def test_a_mood_survives_a_restart_and_keeps_fading(tmp_path) -> None:
    clock = Clock()
    path = tmp_path / "mood.json"
    Mood(now=clock, path=path).felt("sad")

    clock.advance(timedelta(minutes=30))
    after = Mood(now=clock, path=path)
    assert after.current == "sad"
    assert after.strength < 0.6

    clock.advance(timedelta(hours=6))
    assert Mood(now=clock, path=path).current is None


def test_a_broken_mood_file_is_no_mood(tmp_path) -> None:
    path = tmp_path / "mood.json"
    path.write_text("{not json")
    assert Mood(path=path).current is None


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
