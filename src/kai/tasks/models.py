"""Tasks, their schedules, and the record of every attempt."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import StrEnum
from typing import Any


class Trigger(StrEnum):
    ONCE = "once"
    """At one moment, then never again. The task disables itself afterwards."""

    EVERY = "every"
    """On an interval, measured from the scheduled time rather than from when
    the last run finished - otherwise a job that takes four minutes silently
    becomes a fourteen-minute schedule instead of a ten-minute one."""

    DAILY = "daily"
    """At a local time of day. Local, not UTC: "back up at 3am" means 3am where
    the machine is, and following the clock through a daylight-saving change is
    the behaviour a person expects."""

    ON_EVENT = "on_event"
    """When something named happens. No clock involved."""


class TaskState(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"
    """Stopped by a person, or by finishing a `once`. Kept rather than deleted -
    knowing a task existed and was switched off is information."""

    FAILING = "failing"
    """Exhausted its retries on the last occurrence. Still scheduled: the next
    occurrence is a fresh chance, and a nightly backup that failed once should
    try again tomorrow rather than stay broken until somebody notices."""


class Outcome(StrEnum):
    OK = "ok"
    FAILED = "failed"
    REFUSED = "refused"
    """Blocked by policy - the stop switch, or a rate limit. Not the task's
    fault and not a reason to spend a retry."""

    SKIPPED = "skipped"
    """The scheduler chose not to run it: already running, or catching up on an
    occurrence it deliberately collapsed."""


@dataclass(frozen=True, slots=True)
class Retry:
    """How hard to try again before giving up on one occurrence."""

    attempts: int = 3
    backoff_seconds: float = 30.0
    """Doubles each time: 30s, 60s, 120s. Bounded by `attempts` rather than by a
    ceiling, because three doublings is the whole budget anyway."""

    def delay_for(self, attempt: int) -> float:
        """Seconds to wait before attempt number `attempt` (1-based)."""
        return self.backoff_seconds * (2 ** max(0, attempt - 1))


@dataclass(frozen=True, slots=True)
class Schedule:
    """When a task is due."""

    trigger: Trigger
    at: datetime | None = None
    """For `once`."""

    every: timedelta | None = None
    """For `every`."""

    daily_at: time | None = None
    """For `daily`, in local time."""

    event: str | None = None
    """For `on_event`."""

    def __post_init__(self) -> None:
        required = {
            Trigger.ONCE: ("at", self.at),
            Trigger.EVERY: ("every", self.every),
            Trigger.DAILY: ("daily_at", self.daily_at),
            Trigger.ON_EVENT: ("event", self.event),
        }[self.trigger]
        if required[1] is None:
            raise ValueError(f"a {self.trigger.value!r} schedule needs {required[0]!r}")
        if self.every is not None and self.every.total_seconds() < 60:
            # A one-second schedule is a busy loop with extra steps, and the
            # tick interval means it could not be honoured anyway.
            raise ValueError("an interval schedule must be at least a minute")

    @property
    def interval(self) -> timedelta:
        """The interval of an `every` schedule.

        `__post_init__` guarantees this is set for the trigger that uses it, but
        a guarantee living in a constructor is invisible to everything reading
        the field afterwards - which is why every use of `self.every` had to be
        written as if it might be None while knowing it could not be. These
        accessors put the invariant where the reader is.
        """
        if self.every is None:
            raise ValueError(f"a {self.trigger.value!r} schedule has no interval")
        return self.every

    @property
    def moment(self) -> datetime:
        """The one moment a `once` schedule fires at."""
        if self.at is None:
            raise ValueError(f"a {self.trigger.value!r} schedule has no moment")
        return self.at

    @property
    def time_of_day(self) -> time:
        """The local time a `daily` schedule fires at."""
        if self.daily_at is None:
            raise ValueError(f"a {self.trigger.value!r} schedule has no time of day")
        return self.daily_at

    def describe(self) -> str:
        """One line, for a person reading a list of tasks."""
        match self.trigger:
            case Trigger.ONCE:
                return f"once at {self.moment:%Y-%m-%d %H:%M}"
            case Trigger.EVERY:
                return f"every {self.interval.total_seconds() / 60:g} minutes"
            case Trigger.DAILY:
                return f"daily at {self.time_of_day:%H:%M} local"
            case _:
                return f"when {self.event!r} happens"


@dataclass(frozen=True, slots=True)
class Attempt:
    """One execution of a task, successful or not."""

    id: int
    task_id: int
    at: datetime
    attempt: int
    outcome: Outcome
    detail: str
    duration_ms: float | None
    trace: str | None
    """Ask `/observability/traces/{trace}` what it actually did."""


@dataclass(frozen=True, slots=True)
class Task:
    """Something Kai does later, and possibly again."""

    id: int
    name: str
    action: str
    """Names an entry in the action registry. Never code."""

    arguments: dict[str, Any]
    schedule: Schedule
    state: TaskState
    retry: Retry
    created_at: datetime
    next_due: datetime | None = None
    """`None` for an event-triggered task, which has no clock."""

    last_run: datetime | None = None
    last_outcome: Outcome | None = None
    attempts: tuple[Attempt, ...] = field(default_factory=tuple)

    @property
    def runnable(self) -> bool:
        """Disabled tasks never run. Failing ones still get their next turn."""
        return self.state is not TaskState.DISABLED

    def due_at(self, now: datetime) -> bool:
        return self.runnable and self.next_due is not None and self.next_due <= now
