"""What Kai is currently feeling, and how much of it is left.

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

## It fades; it is not switched off (Phase 6)

Until 2026-09-30 a mood was a flag: fully there for thirty minutes, then gone,
and wiped by the first `<neutral>` reply, a new page or a restart. The owner
asked for the opposite - a feeling that decays on its own, across sessions.

So a mood has a **strength**, and the strength halves on a clock that depends
on the feeling: surprise is over in minutes, sadness lingers for an hour and
more. What happens in the conversation moves it:

- the same feeling again **adds** to what is left (a second sad turn is sadder);
- a different feeling **replaces** it;
- a `<neutral>` reply lets go of **half** of it, rather than all of it - one
  even-toned sentence in the middle of a sad evening is not the end of the
  sadness.

Below `FAINT` it is gone, and nothing is said about it. It is written to disk
on every change, so a new conversation, a reloaded page or a restarted service
meets the Kai that was there - less of it, the longer it has been.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Final

from kai.logging import get_logger

log = get_logger(__name__)

NEUTRAL: Final[str] = "neutral"
"""The absence of a mood rather than one of them. Never carried forward: a line
saying "you were feeling neutral" is noise with a cost."""

HALF_LIFE: Final[dict[str, timedelta]] = {
    "surprised": timedelta(minutes=8),
    "excited": timedelta(minutes=12),
    "confused": timedelta(minutes=12),
    "curious": timedelta(minutes=15),
    "happy": timedelta(minutes=30),
    "relaxed": timedelta(minutes=30),
    "annoyed": timedelta(minutes=40),
    "angry": timedelta(minutes=45),
    "concerned": timedelta(minutes=60),
    "sad": timedelta(minutes=90),
}
"""How long each feeling takes to lose half its strength. Stated, not
measured - there is nothing to measure - but stated per feeling, because a
start wears off faster than a grief."""

DEFAULT_HALF_LIFE: Final[timedelta] = timedelta(minutes=25)

FELT: Final[float] = 0.6
"""The strength of a feeling just expressed once."""

AGAIN: Final[float] = 0.25
"""What expressing the same feeling again adds to what is left of it."""

FAINT: Final[float] = 0.15
"""Below this there is no mood to speak of. With `FELT`, a feeling expressed
once lasts two half-lives: about an hour for happy, three for sad."""

LETTING_GO: Final[float] = 0.5
"""What a `<neutral>` reply leaves of the feeling before it."""

JUST_NOW: Final[timedelta] = timedelta(minutes=3)


class Mood:
    """The mood Kai last expressed, and how much of it is left."""

    def __init__(
        self,
        *,
        now: Callable[[], datetime] | None = None,
        path: Path | None = None,
    ) -> None:
        self._emotion: str | None = None
        self._strength = 0.0
        self._at: datetime | None = None
        self._now = now or (lambda: datetime.now().astimezone())
        self._path = path
        self._load()

    # -- what happened --------------------------------------------------------

    def felt(self, emotion: str) -> None:
        """Record what Kai just expressed."""
        left = self.strength
        if emotion == NEUTRAL:
            if self._emotion is not None:
                self._set(self._emotion, left * LETTING_GO)
            return
        if emotion == self._emotion and left >= FAINT:
            self._set(emotion, min(1.0, left + AGAIN))
        else:
            self._set(emotion, FELT)
        log.debug("mood: %s (%.2f)", emotion, self._strength)

    # -- what is left -----------------------------------------------------------

    @property
    def strength(self) -> float:
        """How much of the feeling is left now, 0 to 1."""
        if self._emotion is None or self._at is None:
            return 0.0
        elapsed = max(timedelta(0), self._now() - self._at)
        half = HALF_LIFE.get(self._emotion, DEFAULT_HALF_LIFE)
        return self._strength * 0.5 ** (elapsed / half)

    @property
    def current(self) -> str | None:
        """What Kai is feeling, or `None` once it has faded."""
        return self._emotion if self.strength >= FAINT else None

    def as_context(self) -> str:
        """The line that goes in front of the model, or nothing at all.

        Worded as continuity rather than as an instruction. "You are feeling
        angry" is a stage direction and produces a performance; this says what
        was true and how much of it remains, and leaves the model free to have
        moved on - which is what a mood carrying forward actually means.
        """
        emotion = self.current
        if emotion is None or self._at is None:
            return ""
        age = self._now() - self._at
        left = self.strength
        if age <= JUST_NOW:
            return (
                f"A moment ago you were feeling {emotion}. Let that carry into "
                f"this reply if it still fits, and do not mention it."
            )
        if left >= 2 * FAINT:
            return (
                f"{_ago(age).capitalize()} you were feeling {emotion}, and much "
                f"of it is still with you. Let it colour this reply if it still "
                f"fits, and do not mention it."
            )
        return (
            f"There is still a trace of feeling {emotion} from {_ago(age)}. It "
            f"may colour this reply slightly; do not mention it."
        )

    # -- keeping it ---------------------------------------------------------------

    def _set(self, emotion: str, strength: float) -> None:
        if strength < FAINT:
            self._emotion, self._strength, self._at = None, 0.0, None
        else:
            self._emotion, self._strength, self._at = emotion, strength, self._now()
        self._save()

    def _save(self) -> None:
        if self._path is None:
            return
        state = {
            "emotion": self._emotion,
            "strength": round(self._strength, 4),
            "at": self._at.isoformat() if self._at else None,
        }
        try:
            self._path.write_text(json.dumps(state), encoding="utf-8")
        except OSError as exc:
            # A mood that cannot be written is a mood that does not survive a
            # restart - the old behaviour, and never worth failing a reply for.
            log.warning("could not save the mood to %s: %s", self._path, exc)

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            state = json.loads(self._path.read_text(encoding="utf-8"))
            emotion, at = state.get("emotion"), state.get("at")
            if emotion and at:
                self._emotion = str(emotion)
                self._strength = float(state.get("strength", 0.0))
                self._at = datetime.fromisoformat(at)
        except (OSError, ValueError, TypeError) as exc:
            log.warning("could not read the mood from %s: %s", self._path, exc)
            self._emotion, self._strength, self._at = None, 0.0, None


def _ago(age: timedelta) -> str:
    minutes = round(age.total_seconds() / 60)
    if minutes < 50:
        return f"about {max(minutes, 5) // 5 * 5} minutes ago"
    hours = round(minutes / 60)
    return "about an hour ago" if hours <= 1 else f"about {hours} hours ago"
