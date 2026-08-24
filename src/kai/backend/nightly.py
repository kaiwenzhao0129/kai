"""Wiring the diary to the modules it is not allowed to import, and running it.

Two jobs, both of them this layer's by definition. The diary takes its material
and its model as injected callables so that it never imports memory or the
brain; somebody has to supply them, and the backend is the somebody. And the
nightly run is a scheduling concern, which belongs to the service that is
already always-on rather than to a module that should stay a library.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

from kai.brain import Brain
from kai.config import DiaryConfig
from kai.diary import Diary, Entry, Source
from kai.logging import get_logger
from kai.memory import Memory
from kai.personality import Personality

log = get_logger(__name__)

SKIP_ROLES = frozenset({"system"})
"""System messages are Kai's own instructions, not part of anyone's day."""


def sources_from(memory: Memory):
    """A `Sources` callable reading the day out of memory.

    The flattening is the point: turns and memories arrive at the diary as one
    kind of thing, so the diary never learns that they were two.
    """

    def gather(start: datetime, end: datetime) -> Sequence[Source]:
        record = [
            Source(at=turn.created_at, kind="turn", who=turn.role, text=turn.content)
            for turn in memory.turns_between(start, end)
            if turn.role not in SKIP_ROLES
        ]
        record += [
            Source(at=item.updated_at, kind=item.kind.value, text=item.content)
            for item in memory.memories_between(start, end)
        ]
        return record

    return gather


def writer_from(brain: Brain):
    """A `Writer` callable. One completion, no history, no tools."""

    def write(system: str, prompt: str) -> str:
        return brain.ask(prompt, system=system)

    return write


def write_day(
    day: date,
    *,
    diary: Diary,
    memory: Memory,
    brain: Brain,
    personality: Personality,
) -> Entry | None:
    """Compose the four modules and write one day. Returns the entry or None."""
    return diary.write(
        day,
        sources=sources_from(memory),
        writer=writer_from(brain),
        voice=personality.system_prompt(),
        model=brain.model,
    )


def catch_up(
    *,
    diary: Diary,
    memory: Memory,
    brain: Brain,
    personality: Personality,
) -> int:
    """Write every finished day that is still owed one. Returns how many."""
    written = diary.catch_up(
        sources=sources_from(memory),
        writer=writer_from(brain),
        voice=personality.system_prompt(),
        model=brain.model,
    )
    if written:
        log.info(
            "wrote %d diary entr%s",
            len(written),
            "y" if len(written) == 1 else "ies",
        )
    return len(written)


def _seconds_until(target: time, now: datetime | None = None) -> float:
    """Seconds from now to the next local occurrence of a time of day."""
    now = now or datetime.now().astimezone()
    nxt = now.replace(hour=target.hour, minute=target.minute, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


def start(
    config: DiaryConfig,
    *,
    diary: Diary,
    memory: Memory,
    brain: Brain,
    personality: Personality,
) -> threading.Event | None:
    """Run the diary nightly, in the background. Returns its stop switch.

    A daemon thread and `Event.wait`, not a scheduler dependency. One job a day
    does not justify a library, and this shape follows `_start_up` in `app.py`:
    nothing in here may take the backend down, so the loop catches everything
    and simply tries again tomorrow.

    Sleeping to a wall-clock time rather than looping on an interval means a
    host that suspends for six hours wakes up and writes what it owes, instead
    of drifting six hours later every time it happens.
    """
    if not config.enabled:
        log.info("diary is disabled; no entries will be written")
        return None

    stop = threading.Event()

    def run() -> None:
        # At startup, before the first sleep: a restart is the common way a
        # night gets missed, and the whole point of catch-up is that it does
        # not matter when it runs.
        _safely(diary=diary, memory=memory, brain=brain, personality=personality)
        while not stop.is_set():
            if stop.wait(_seconds_until(config.write_at)):
                return
            _safely(diary=diary, memory=memory, brain=brain, personality=personality)

    threading.Thread(target=run, name="kai-diary", daemon=True).start()
    log.info(
        "diary will be written daily at %s local",
        config.write_at.strftime("%H:%M"),
    )
    return stop


def _safely(**kwargs) -> None:
    try:
        catch_up(**kwargs)
    except Exception:  # pragma: no cover - defensive
        log.exception("the diary run failed; the day stays owed")


__all__ = [
    "sources_from",
    "writer_from",
    "write_day",
    "catch_up",
    "start",
]
