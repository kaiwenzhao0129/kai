"""What Kai records about its own behaviour."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class Generation:
    """One call to a model, and what it cost.

    `Completion` already carries all of this and every one was thrown away
    before this module. "Which model answered" had no answer once the response
    was sent, which made every question about drift unanswerable too.
    """

    id: int
    at: datetime
    trace: str | None
    node: str
    model: str
    duration_ms: float | None
    tokens: int | None
    prompt_tokens: int | None
    ok: bool
    error: str | None


class Verdict(StrEnum):
    PASS = "pass"
    FAIL = "fail"

    SKIPPED = "skipped"
    """The check could not run - no model, no memory, tools off. Not a failure:
    a check that reports FAIL when it was never able to look is worse than one
    that says nothing, because it trains people to ignore red."""


@dataclass(frozen=True, slots=True)
class CheckResult:
    """What one behavioural check found."""

    id: int
    at: datetime
    name: str
    verdict: Verdict
    expected: str
    observed: str
    duration_ms: float | None

    @property
    def ok(self) -> bool:
        return self.verdict is not Verdict.FAIL
