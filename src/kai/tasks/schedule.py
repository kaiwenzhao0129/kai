"""Working out when a task is next due.

Pure functions over a `Schedule` and a moment. No clock of its own and no state,
so every rule here is testable by passing in a time rather than by waiting for
one — which is the only way daylight-saving behaviour ever gets tested at all.

## Catching up, once

The hard case is a machine that was off. If Kai is closed on Friday and opened
on Monday, an hourly task missed seventy-two occurrences. Running seventy-two
times is never what anybody wanted; it is a thundering herd caused by a laptop
lid.

So a missed schedule advances to **the next occurrence from now**, and the task
runs once. The occurrences in between are gone, deliberately, and
`docs/tasks.md` says so. A task that genuinely must account for every interval
needs to look at what it last processed rather than trusting how often it was
called - which is what the diary already does with `catch_up`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from kai.tasks.models import Schedule, Trigger


def local_now() -> datetime:
    """Now, in the machine's own timezone.

    Local rather than UTC because `daily_at` means what a person means by a time
    of day. Everything is stored as an aware datetime, so comparisons across the
    two are still correct.
    """
    return datetime.now().astimezone()


def first_due(schedule: Schedule, now: datetime | None = None) -> datetime | None:
    """When a newly created task should first run.

    `None` for an event-triggered task: it has no clock, and giving it a
    plausible-looking due date would make it appear in "what is coming up".
    """
    now = now or local_now()
    match schedule.trigger:
        case Trigger.ONCE:
            return schedule.moment
        case Trigger.EVERY:
            # Immediately. A task created as "every ten minutes" that waits ten
            # minutes before its first run looks broken for ten minutes.
            return now
        case Trigger.DAILY:
            return _next_daily(schedule, now)
        case _:
            return None


def next_due(
    schedule: Schedule, after: datetime, now: datetime | None = None
) -> datetime | None:
    """When a task that just ran should run again.

    `after` is the occurrence that was just served, not the moment the work
    finished. Intervals measured from completion turn a ten-minute schedule into
    a fourteen-minute one as soon as the job takes four minutes.
    """
    now = now or local_now()
    match schedule.trigger:
        case Trigger.ONCE:
            return None  # It happened. The caller disables the task.
        case Trigger.EVERY:
            interval = schedule.interval
            nxt = after + interval
            if nxt <= now:
                # Missed one or more. Collapse to the next future occurrence
                # rather than replaying the backlog - see the module docstring.
                behind = (now - nxt) // interval + 1
                nxt += interval * behind
            return nxt
        case Trigger.DAILY:
            return _next_daily(schedule, now)
        case _:
            return None


def _next_daily(schedule: Schedule, now: datetime) -> datetime:
    """The next local occurrence of a time of day, today or tomorrow."""
    wanted = schedule.time_of_day
    candidate = now.replace(
        hour=wanted.hour,
        minute=wanted.minute,
        second=0,
        microsecond=0,
    )
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def to_utc(value: datetime | None) -> datetime | None:
    """For storage. Naive values are assumed local, never UTC.

    Assuming naive means local is the safer of the two mistakes: a `daily_at`
    written by a person is local by definition, and treating it as UTC would
    move every schedule by the timezone offset without anything looking wrong.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.astimezone()
    return value.astimezone(UTC)
