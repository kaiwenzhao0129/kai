"""The canvas - what Kai is showing, beside the avatar, right now.

Track B of `specs/language-canvas-persona.md` (§6). The spec deferred a spatial
canvas "until a conversation needs to *show* something". This is that: a small
board of three places around the companion where Kai can put a note, a list, a
timer or a 3D shape, and a scene (a room, a night sky) behind all of it.

**This module must not contain** rendering, HTTP or anything about the device
bus. It holds the board, validates what goes on it and says when it changed.
The browser draws it (`avatar/canvas/canvas.js`), `backend/device.py` carries
the change, and `tools/builtin/canvas.py` lets the model use it.

## Why it is ephemeral

Like the device state, the board describes the present tense. A timer from
before a restart has no one counting it down, and a note from yesterday is
clutter rather than memory. Nothing here is persisted; a restart is a clean
board in the active persona's scene.

## Why three named places, not coordinates

The model is bad at coordinates and good at words, which is why attention is
`user` and `ahead` rather than angles. `left`, `right` and `top` are places a
renderer can resolve for any screen - on a phone in portrait they become rows
above and below - and three is a board you can read at a glance. A fourth thing
replaces the oldest, so the board cannot grow without bound.

## Why expiry is relative

Items carry *seconds remaining*, computed when they are read, not a timestamp.
The phone and Venus disagree about the time by however much, and a timer that
ends early or late by the skew is a timer that lies.
"""

from __future__ import annotations

import itertools
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final

from kai.errors import KaiError
from kai.logging import get_logger

__all__ = [
    "COLORS",
    "KINDS",
    "SCENES",
    "SHAPES",
    "SLOTS",
    "Canvas",
    "CanvasError",
    "Item",
]

log = get_logger(__name__)

KINDS: Final[tuple[str, ...]] = ("note", "timer", "shape")
SLOTS: Final[tuple[str, ...]] = ("left", "right", "top")
SCENES: Final[tuple[str, ...]] = (
    "plain",
    "room",
    "cozy",
    "indoor",
    "night",
    "sunset",
    "sakura",
    "seaside",
    "library",
    "auto",
)
"""`plain` is the page as it always was: the avatar over a gradient. `auto` is
whichever of the others fits the hour where the page is open (Phase 6) - the
page decides, because the page knows what time it is for the person looking."""

SHAPES: Final[tuple[str, ...]] = (
    "cube",
    "sphere",
    "cone",
    "cylinder",
    "torus",
    "pyramid",
)
COLORS: Final[dict[str, str]] = {
    "red": "#e0565b",
    "orange": "#f0954a",
    "yellow": "#f2cf5b",
    "green": "#5fbf7f",
    "blue": "#5b8def",
    "purple": "#9b6ef0",
    "pink": "#f08ab8",
    "white": "#f4f4f6",
    "grey": "#9aa0ab",
    "black": "#2a2d34",
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

NOTE_TTL_S: Final[float] = 15 * 60
"""A note or shape stays a quarter of an hour. Long enough to read and use, and
short enough that a board left alone clears itself."""

TIMER_LINGER_S: Final[float] = 2 * 60
"""A finished timer stays this long, so "it's done" is seen, not just missed."""

MAX_TIMER_S: Final[float] = 24 * 60 * 60
MAX_LINES: Final[int] = 8
MAX_TITLE: Final[int] = 60
MAX_LINE: Final[int] = 80
"""A panel beside a face, not a document. Past this it would be unreadable on a
phone, so it is cut rather than shrunk."""


class CanvasError(KaiError):
    """Something that cannot go on the board, said so the model can fix it."""


@dataclass(frozen=True, slots=True)
class Item:
    """One thing on the board."""

    id: int
    kind: str
    slot: str
    title: str
    lines: tuple[str, ...] = ()
    shape: str | None = None
    color: str | None = None
    created: float = 0.0
    """`time.monotonic()` when shown. Ordering and expiry only - never sent."""
    ends: float | None = None
    """A timer's end, monotonic."""
    expires: float = 0.0

    def as_dict(self, now: float) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "slot": self.slot,
            "title": self.title,
            "lines": list(self.lines),
            "expires_in_s": round(max(0.0, self.expires - now), 1),
        }
        if self.kind == "shape":
            out["shape"] = self.shape
            out["color"] = self.color
        if self.ends is not None:
            out["remaining_s"] = round(max(0.0, self.ends - now), 1)
            out["total_s"] = round(self.ends - self.created, 1)
        return out


@dataclass
class _Board:
    scene: str = "indoor"
    items: dict[str, Item] = field(default_factory=dict)
    revision: int = 0


class Canvas:
    """The board, and one callback for when it changes.

    `on_change` gets the new revision. The backend points it at the device bus,
    so every open page learns of a change on the stream it already holds and
    then fetches the board. It is called outside the lock and must not raise
    into a writer: a page that is not listening is not the writer's problem.
    """

    def __init__(
        self,
        on_change: Callable[[int], object] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._board = _Board()
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._clock = clock
        self._on_change = on_change

    # -- reading ------------------------------------------------------------

    @property
    def revision(self) -> int:
        with self._lock:
            return self._board.revision

    @property
    def scene(self) -> str:
        with self._lock:
            return self._board.scene

    def snapshot(self) -> dict[str, Any]:
        """The board as a page draws it. Expired items are dropped here too."""
        now = self._clock()
        with self._lock:
            self._prune(now)
            items = sorted(
                self._board.items.values(), key=lambda i: SLOTS.index(i.slot)
            )
            return {
                "scene": self._board.scene,
                "revision": self._board.revision,
                "items": [item.as_dict(now) for item in items],
            }

    def describe(self) -> str:
        """One line for the model: what is on the board now."""
        board = self.snapshot()
        if not board["items"]:
            return f"The board is empty (scene: {board['scene']})."
        parts = [f"{i['slot']}: {i['kind']} {i['title']!r}" for i in board["items"]]
        return f"On the board (scene: {board['scene']}): " + "; ".join(parts) + "."

    # -- writing ------------------------------------------------------------

    def show(
        self,
        kind: str,
        title: str,
        *,
        lines: list[str] | tuple[str, ...] | str = (),
        slot: str | None = None,
        seconds: float | None = None,
        shape: str | None = None,
        color: str | None = None,
    ) -> Item:
        """Put something on the board. Raises `CanvasError` with a reason."""
        kind = (kind or "").strip().lower()
        if kind not in KINDS:
            raise CanvasError(f"kind must be one of {', '.join(KINDS)}, got {kind!r}")
        title = _clip(title, MAX_TITLE)
        body = _lines(lines)
        if not title and not body and kind == "note":
            raise CanvasError("a note needs a title or some lines")

        now = self._clock()
        ends = None
        expires = now + NOTE_TTL_S
        if kind == "timer":
            if seconds is None or not 0 < float(seconds) <= MAX_TIMER_S:
                raise CanvasError(
                    "a timer needs a length between 1 second and 24 hours"
                )
            ends = now + float(seconds)
            expires = ends + TIMER_LINGER_S
            title = title or _duration(float(seconds))
        if kind == "shape":
            shape = (shape or "cube").strip().lower()
            if shape not in SHAPES:
                raise CanvasError(
                    f"shape must be one of {', '.join(SHAPES)}, got {shape!r}"
                )
            color = _color(color)
        else:
            shape = color = None

        with self._lock:
            self._prune(now)
            place = self._place(slot, now)
            item = Item(
                id=next(self._ids),
                kind=kind,
                slot=place,
                title=title,
                lines=body,
                shape=shape,
                color=color,
                created=now,
                ends=ends,
                expires=expires,
            )
            self._board.items[place] = item
            revision = self._bump()
        self._notify(revision)
        return item

    def clear(self, slot: str | None = None) -> int:
        """Take one place, or everything, off the board. Returns how many went."""
        if slot is not None and slot not in SLOTS:
            raise CanvasError(f"slot must be one of {', '.join(SLOTS)}, got {slot!r}")
        with self._lock:
            if slot is None:
                gone = len(self._board.items)
                self._board.items.clear()
            else:
                gone = 1 if self._board.items.pop(slot, None) is not None else 0
            if not gone:
                return 0
            revision = self._bump()
        self._notify(revision)
        return gone

    def set_scene(self, scene: str) -> bool:
        """Change what is behind the avatar. Returns whether anything changed."""
        scene = (scene or "").strip().lower()
        if scene not in SCENES:
            raise CanvasError(
                f"scene must be one of {', '.join(SCENES)}, got {scene!r}"
            )
        with self._lock:
            if self._board.scene == scene:
                return False
            self._board.scene = scene
            revision = self._bump()
        self._notify(revision)
        return True

    # -- internals ----------------------------------------------------------

    def _place(self, slot: str | None, now: float) -> str:
        """The asked-for place, else the first free one, else the oldest.

        **A running timer is never replaced for being in the way.** Measured
        2026-09-28 against `qwen3:14b`: asked for "a red cube" with a tea timer
        running on the left, the model named `left` and the timer vanished
        mid-count. The person asked for a cube, not for the timer to go; so a
        running timer is passed over while anything else could make room, and
        `clear_canvas` is how one is taken down on purpose.
        """
        items = self._board.items
        if slot:
            slot = slot.strip().lower()
            if slot not in SLOTS:
                raise CanvasError(
                    f"slot must be one of {', '.join(SLOTS)}, got {slot!r}"
                )
            if not _running(items.get(slot), now):
                return slot
        for place in SLOTS:
            if place not in items:
                return place
        spare = [i for i in items.values() if not _running(i, now)]
        return min(spare or items.values(), key=lambda i: i.created).slot

    def _prune(self, now: float) -> None:
        # Silent: no revision bump. Every reader drops expired items itself by
        # `expires_in_s`, so the page and the board already agree.
        for place, item in list(self._board.items.items()):
            if item.expires <= now:
                del self._board.items[place]

    def _bump(self) -> int:
        self._board.revision += 1
        return self._board.revision

    def _notify(self, revision: int) -> None:
        if self._on_change is None:
            return
        try:
            self._on_change(revision)
        except Exception:  # noqa: BLE001 - see the class docstring
            log.exception("canvas change was not delivered")


def _running(item: Item | None, now: float) -> bool:
    return item is not None and item.ends is not None and item.ends > now


def _clip(text: object, limit: int) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _lines(lines: list[str] | tuple[str, ...] | str) -> tuple[str, ...]:
    """Lines from a list, or from one string split on newlines or semicolons -
    the shape a model writes a list in when it has only a string to write."""
    if isinstance(lines, str):
        raw = re.split(r"\n|;", lines)
    else:
        raw = [str(line) for line in lines]
    cleaned = [_clip(line.strip().lstrip("-•* ").strip(), MAX_LINE) for line in raw]
    return tuple(line for line in cleaned if line)[:MAX_LINES]


def _color(color: str | None) -> str:
    value = (color or "blue").strip().lower()
    if value in COLORS:
        return COLORS[value]
    if _HEX.match(value):
        return value
    raise CanvasError(
        f"color must be one of {', '.join(COLORS)} or #rrggbb, got {color!r}"
    )


def _duration(seconds: float) -> str:
    minutes, secs = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    if minutes:
        return f"{minutes} min {secs} s" if secs else f"{minutes} min"
    return f"{secs} s"
