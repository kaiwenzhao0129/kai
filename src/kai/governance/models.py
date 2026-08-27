"""Audit entries, verdicts, and the limits that produce them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Outcome(StrEnum):
    """What became of one attempt to act."""

    ALLOWED = "allowed"
    """Permitted and run. `ok` says whether it then worked."""

    REFUSED = "refused"
    """Stopped by policy before anything happened. The most interesting line in
    an audit log, and the reason refusals are recorded as carefully as
    successes."""

    TIMED_OUT = "timed_out"
    """Permitted, run, and still going when the caller gave up waiting."""


class Refusal(StrEnum):
    """Why something was refused. A closed set, so it can be counted."""

    STOPPED = "stopped"
    RATE_LIMIT = "rate_limit"


@dataclass(frozen=True, slots=True)
class Limits:
    """The ceilings. All of them off by default when unset is meaningless.

    Numbers rather than policy objects because these are knobs somebody will
    want to change at three in the morning, and a knob you can read off a status
    page is worth more than one that is expressive.
    """

    timeout_seconds: float = 30.0
    """Wall clock for one tool call. Not a guarantee that the tool stops - see
    the module docstring - only that the caller stops waiting."""

    per_minute: int = 60
    """Total tool calls allowed in any sixty-second window."""

    per_minute_per_tool: int = 30
    """The same, for any single tool. Catches a loop hammering one thing while
    the global budget still looks healthy."""

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.per_minute < 1 or self.per_minute_per_tool < 1:
            raise ValueError("rate limits must allow at least one call")


@dataclass(frozen=True, slots=True)
class Event:
    """One line of the audit log.

    Append-only and never updated. An audit entry that can be edited after the
    fact is a story rather than a record, and the only thing worse than no log
    is a log that is trusted and wrong.
    """

    id: int
    at: datetime
    tool: str
    permission: str
    outcome: Outcome
    ok: bool | None
    """Whether the tool reported success. `None` when it never ran."""

    reason: str | None
    """Why it was refused, or how it failed. `None` when it simply worked."""

    duration_ms: float | None
    trace: str | None = None
    """Which run or request this belonged to.

    The join `docs/governance.md` said was missing. Without it an auditor can
    see that a file was written and never learn what wanted it written.
    """

    arguments: str = ""
    """The arguments, rendered for reading rather than for replay.

    Deliberately a summary string and not the original mapping: an audit log is
    read by a person asking what happened, and storing something that can be
    fed straight back into a tool makes the log a source of commands.
    """


@dataclass(frozen=True, slots=True)
class Stop:
    """Whether Kai is halted, and why."""

    active: bool
    reason: str | None = None
    at: datetime | None = None
    by: str | None = None
