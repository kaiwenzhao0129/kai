"""What Kai is currently feeling, and for how long that still counts.

Kai has *expressed* a mood since the marker existed: the model emits one, the
backend strips it, the device renders it on the avatar's face. Nothing ever
carried it back. Kai felt something and had forgotten it by the next sentence,
which is a strange thing for a companion to do and the clearest missing piece
of what `specs/phase-4.md` calls dynamic state.

## Why this is not stored on the device

The device already holds an `emotion`, and reading it back from there would be
the shortest path. It would also be the wrong one. Phase 4 draws the line
plainly — **the brain decides what, the companion decides how it is
expressed** — so a feeling is brain state that the companion *renders*. Taking
it back out of the renderer would make the presentation layer the source of
truth for an internal state, which is the inversion that architecture exists to
prevent. The device is still told; it is simply not asked.

## Why it goes in the context block and not the system prompt

`Brain.build_messages` reuses the cached prompt prefix only while it is
unchanged, so anything that varies every turn placed in front of the
conversation costs a full prompt evaluation every turn. A mood varies *within* a
conversation, which is the worst case for that.

So it rides where recalled memories ride — after the history, before the
question — and costs nothing. This is the same answer the whole personality
question gets: **stable identity belongs in message[0]; anything that changes
belongs in the context block.**

## Why it expires

A mood from three hours ago is not a mood, it is a stale flag. Someone who
comes back after lunch should not meet a Kai still annoyed about a tool failure
from before. `FRESH_FOR` is the window in which carrying it forward is
continuity rather than confusion.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final

from kai.logging import get_logger

log = get_logger(__name__)

FRESH_FOR: Final[timedelta] = timedelta(minutes=30)
"""How long a felt mood is still the current one.

Long enough to cover a conversation with pauses in it, short enough that coming
back after lunch meets a Kai that has moved on. Not a measured number - there
is nothing here to measure - but a stated one, so it can be argued with.
"""

NEUTRAL: Final[str] = "neutral"
"""The absence of a mood rather than one of them. Never carried forward: a line
saying "you were feeling neutral" is noise with a cost."""


class Mood:
    """The mood Kai last expressed, while it is still current.

    Deliberately tiny and deliberately not persisted. A restart is a fresh
    start, and a feeling that survived one would be stranger than a feeling
    that did not.
    """

    def __init__(
        self,
        *,
        window: timedelta = FRESH_FOR,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._emotion: str | None = None
        self._at: datetime | None = None
        self._window = window
        self._now = now or (lambda: datetime.now().astimezone())

    def felt(self, emotion: str) -> None:
        """Record what Kai just expressed.

        `neutral` clears rather than sets. It is the model saying it has no
        particular feeling, and storing that as a feeling would carry an
        emptiness forward as though it were a state.
        """
        if emotion == NEUTRAL:
            self._emotion, self._at = None, None
            return
        self._emotion, self._at = emotion, self._now()
        log.debug("mood: %s", emotion)

    @property
    def current(self) -> str | None:
        """What Kai is feeling, or `None` if that has gone stale."""
        if self._emotion is None or self._at is None:
            return None
        if self._now() - self._at > self._window:
            return None
        return self._emotion

    def as_context(self) -> str:
        """The line that goes in front of the model, or nothing at all.

        Worded as continuity rather than as an instruction. "You are feeling
        angry" is a stage direction and produces a performance; this says what
        was true a moment ago and leaves the model free to have moved on -
        which is what a mood carrying forward actually means.
        """
        emotion = self.current
        if emotion is None:
            return ""
        return (
            f"A moment ago you were feeling {emotion}. Let that carry into this "
            f"reply if it still fits, and do not mention it."
        )
