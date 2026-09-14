"""Kai asking whether something is wrong with how it is functioning.

`specs/phase-4.md` §14, and its last line is the whole contract:

> **It generates findings. It changes nothing.**

## Why this is not more checks

`checks.py` asks *"does this behaviour still hold, right now?"* - one assertion,
one verdict, this instant. It is the right shape for that question and it has
one blind spot that no amount of adding checks can close: **a verdict says
nothing about the run before it.**

This reads the record instead. Every finding here is a statement no single
outcome could make, and the evidence for that is on this host:

    /health  ok, nothing failing              <- true, and
    brain-answers failed 62 of the last 100   <- also true

The second sentence is the one that matters after the thirty-hour outage of
2026-09-13, where a green light stayed green because nothing was looking at
*how often* it had been red. `docs/observability.md` drew the lesson for
`/health`; this is the same lesson applied to history rather than to wiring.

## Why it lives in observability rather than in a module of its own

`docs/architecture.md` requires a new module to come with an argument that
nothing existing can hold the responsibility. Observability can: it already
owns "what Kai records about its own behaviour", and this is reading that
record back. Module 32 made the opposite argument for the console and was
right to; this one goes the other way and the difference is that there is no
new dependency, no new store, and nothing new to own.

## Nothing is stored

Findings are computed when asked. A stored finding is a stale finding - it
describes a window that has since moved - and storing them would also mean a
migration, a retention policy, and a second source of truth about the same
history. The history is already on disk; this is a view of it.

Which also makes "changes nothing" checkable rather than promised: there is no
write anywhere in this file.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final

from kai.logging import get_logger
from kai.observability.models import CheckResult, Generation, Verdict

log = get_logger(__name__)

WINDOW: Final[int] = 100
"""How many of a check's most recent runs are judged.

Recent rather than all-time, and that is not a detail. `tools-reachable` has
skipped 454 of its 786 runs on this host and has passed every one of the last
hundred - tools were off for a stretch in September. All-time would report a
problem that was fixed, which is the fastest way to teach somebody to stop
reading findings.
"""

ENOUGH: Final[int] = 20
"""Below this many runs, a check is too young to have a pattern.

A check added yesterday that has run twice and skipped both times has not
told us anything yet, and saying so would be noise on the day somebody adds a
check - exactly when they are most likely to be reading this.
"""

MOSTLY_SKIPPED: Final[float] = 0.5
"""Above this, a check is reported as unable to look rather than as passing.

The failure this exists for is documented in `checks.py`:
`_memory_recalls_what_it_stored` called a method that never existed, reported
SKIPPED on every run, and nobody looked - for long enough that it was found by
accident. A check that cannot look is not a check that passed, and the tally in
`/health` counts skipped separately for the same reason and then never mentions
it again.
"""

FAILS_OFTEN: Final[float] = 0.2
"""Above this failure rate, a check is worth a person's attention even if it is
green at this exact moment."""

FLAPPING: Final[int] = 6
"""Verdict changes within the window that mean "unreliable" rather than
"broken".

Measured against this host's history: real faults arrive in *blocks* - an
outage fails every run until it is fixed - and the worst any check has managed
is two transitions in sixty runs. Six is comfortably above the observed noise
and well below what genuine alternation would produce.
"""

LONG_BROKEN: Final[timedelta] = timedelta(hours=24)
"""How long a failure has to persist before "still failing" is its own finding.

A check that fails for an hour is an incident. One that has failed since
Tuesday is a decision somebody has made without noticing they made it.
"""

STOPPED: Final[timedelta] = timedelta(hours=6)
"""How far behind the others a check may fall before it counts as stopped.

Relative to the newest result of any check, not to the clock: a backend that
has been off all week has not stopped running any particular check, and saying
so nine times would bury the one fact that matters.
"""

GENERATIONS_FAILING: Final[float] = 0.1


class Severity(StrEnum):
    """How much attention a finding is asking for.

    Ordering only. Nothing branches on it, nothing is triggered by it, and
    nothing escalates - `phase-4.md` is explicit that this stage generates
    findings and changes nothing, so a severity that *did* something would be
    the first step of the thing it forbids.
    """

    NOTED = "noted"
    WORTH_LOOKING = "worth-looking"
    SERIOUS = "serious"


RANK: Final[dict[Severity, int]] = {
    Severity.SERIOUS: 0,
    Severity.WORTH_LOOKING: 1,
    Severity.NOTED: 2,
}


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing Kai noticed about itself."""

    concern: str
    """A short stable slug, so a reader can tell two findings apart without
    parsing English."""

    subject: str
    """What it is about - a check name, a model name."""

    severity: Severity
    summary: str
    """One sentence, for a person."""

    evidence: str
    """The numbers behind it. A finding a person cannot check is a finding a
    person has to trust, and this file is asking for attention rather than
    granting permission - so it shows its working."""

    detail: str = ""
    """What the check last said when it was not passing, verbatim.

    Counting told us *that* something is wrong and threw away *what*. The
    difference, measured on the first live run of the upgrade advisor:

        62 failures in the last 100 runs
            -> "investigate why brain-answers is failing frequently"

        62 failures; last said: every registered node is offline
            -> something a person can act on

    The checks already write a diagnosis into `observed` - "inference is
    usually falling back to the CPU when this fires; check `ollama ps`" - and
    the first version of this module aggregated all of it away. A count is a
    reason to look; this is where to look.
    """

    def as_dict(self) -> dict[str, Any]:
        return {
            "concern": self.concern,
            "subject": self.subject,
            "severity": self.severity.value,
            "summary": self.summary,
            "evidence": self.evidence,
            "detail": self.detail,
        }


def _by_name(results: Sequence[CheckResult]) -> dict[str, list[CheckResult]]:
    """Newest first, per check, capped at the window."""
    grouped: dict[str, list[CheckResult]] = {}
    for result in sorted(results, key=lambda r: r.id, reverse=True):
        runs = grouped.setdefault(result.name, [])
        if len(runs) < WINDOW:
            runs.append(result)
    return grouped


# -- the critics --------------------------------------------------------------
#
# Each takes what it needs and returns nothing when it has nothing to say.
# Silence is the common case and has to be cheap to produce, or the habit of
# adding a critic dies of noise.


def _last_said(runs: Sequence[CheckResult], verdict: Verdict) -> str:
    """The most recent thing this check said while in that state.

    Newest rather than most common: a check that failed for two different
    reasons this week is best described by the one still happening.
    """
    return next((r.observed for r in runs if r.verdict is verdict and r.observed), "")


def _could_not_look(name: str, runs: Sequence[CheckResult]) -> Finding | None:
    if len(runs) < ENOUGH:
        return None
    skipped = sum(1 for r in runs if r.verdict is Verdict.SKIPPED)
    if skipped / len(runs) < MOSTLY_SKIPPED:
        return None
    return Finding(
        concern="could-not-look",
        subject=name,
        severity=Severity.WORTH_LOOKING,
        summary=(
            f"{name} has been unable to run more often than not. A check that "
            "cannot look is not a check that passed."
        ),
        evidence=f"skipped {skipped} of the last {len(runs)} runs",
        detail=_last_said(runs, Verdict.SKIPPED),
    )


def _never_passed(name: str, runs: Sequence[CheckResult]) -> Finding | None:
    """Different from failing often, and the difference is the useful part: a
    check that has never once passed is more likely to be wrong than the thing
    it is testing."""
    if len(runs) < ENOUGH:
        return None
    if any(r.verdict is Verdict.PASS for r in runs):
        return None
    if all(r.verdict is Verdict.SKIPPED for r in runs):
        return None  # `_could_not_look` has already said this, better.
    return Finding(
        concern="never-passed",
        subject=name,
        severity=Severity.SERIOUS,
        summary=(
            f"{name} has not passed once in the window. A check that has never "
            "worked is usually wrong about what it is asking."
        ),
        evidence=f"0 passes in the last {len(runs)} runs",
        detail=_last_said(runs, Verdict.FAIL),
    )


def _fails_often(name: str, runs: Sequence[CheckResult]) -> Finding | None:
    if len(runs) < ENOUGH:
        return None
    failed = sum(1 for r in runs if r.verdict is Verdict.FAIL)
    if not failed or failed / len(runs) < FAILS_OFTEN:
        return None
    if not any(r.verdict is Verdict.PASS for r in runs):
        return None  # `_never_passed` says it more precisely.
    share = failed / len(runs)
    return Finding(
        concern="fails-often",
        subject=name,
        severity=Severity.SERIOUS if share >= 0.5 else Severity.WORTH_LOOKING,
        summary=(
            f"{name} has failed {share:.0%} of the time recently, whatever it "
            "says at this moment."
        ),
        evidence=f"{failed} failures in the last {len(runs)} runs",
        detail=_last_said(runs, Verdict.FAIL),
    )


def _flapping(name: str, runs: Sequence[CheckResult]) -> Finding | None:
    """Unreliable rather than broken, and invisible to every other view.

    A fault arrives as a block of failures; alternation means the check itself
    or the thing under it is unstable. No single verdict can show this, which
    is the clearest case for reading history at all.
    """
    if len(runs) < ENOUGH:
        return None
    pairs = zip(runs, runs[1:], strict=False)
    changes = sum(1 for a, b in pairs if a.verdict is not b.verdict)
    if changes < FLAPPING:
        return None
    return Finding(
        concern="flapping",
        subject=name,
        severity=Severity.WORTH_LOOKING,
        summary=(
            f"{name} keeps changing its mind. That reads as unreliable rather "
            "than broken, and the two want different fixes."
        ),
        evidence=f"{changes} verdict changes across the last {len(runs)} runs",
    )


def _long_broken(
    name: str, runs: Sequence[CheckResult], since: datetime | None, now: datetime
) -> Finding | None:
    if not runs or runs[0].verdict is not Verdict.FAIL or since is None:
        return None
    age = now - since
    if age < LONG_BROKEN:
        return None
    days = age.days or 1
    return Finding(
        concern="long-broken",
        subject=name,
        severity=Severity.SERIOUS,
        summary=(
            f"{name} has been failing for {days} day{'s' if days > 1 else ''}. "
            "At that age it is a decision rather than an incident."
        ),
        evidence=f"failing since {since.isoformat(timespec='minutes')}",
        detail=_last_said(runs, Verdict.FAIL),
    )


def _stopped_running(
    name: str, runs: Sequence[CheckResult], newest: datetime
) -> Finding | None:
    """A check that quietly stopped being evaluated while the others carried on.

    Measured against the newest result of *any* check rather than against the
    clock, because a backend that has been off all week has not stopped running
    any particular check - and saying so once per check would bury the one fact
    that matters.
    """
    if not runs:
        return None
    behind = newest - runs[0].at
    if behind < STOPPED:
        return None
    hours = int(behind.total_seconds() // 3600)
    return Finding(
        concern="stopped-running",
        subject=name,
        severity=Severity.WORTH_LOOKING,
        summary=(
            f"{name} has stopped being evaluated while the other checks carried "
            "on. Nothing is asserting what it used to assert."
        ),
        evidence=f"last run {hours}h before the most recent check of any kind",
    )


def _generations_failing(generations: Sequence[Generation]) -> list[Finding]:
    """Per model, because "calls are failing" is not useful until it says which.

    Counted rather than timed. Duration would be the obvious second critic and
    is deliberately absent - see `review`.
    """
    by_model: dict[str, list[Generation]] = {}
    for generation in generations:
        by_model.setdefault(generation.model, []).append(generation)

    findings = []
    for model, calls in sorted(by_model.items()):
        if len(calls) < ENOUGH:
            continue
        failed = sum(1 for call in calls if not call.ok)
        if not failed or failed / len(calls) < GENERATIONS_FAILING:
            continue
        reason = next((c.error for c in calls if c.error), None)
        findings.append(
            Finding(
                concern="generations-failing",
                subject=model,
                severity=Severity.SERIOUS,
                summary=(
                    f"{failed / len(calls):.0%} of recent calls to {model} "
                    "failed outright."
                ),
                evidence=(
                    f"{failed} of {len(calls)} calls"
                    + (f"; first error: {reason[:120]}" if reason else "")
                ),
            )
        )
    return findings


def review(
    checks: Sequence[CheckResult],
    generations: Sequence[Generation] = (),
    *,
    failing_since: dict[str, datetime] | None = None,
    now: datetime | None = None,
) -> list[Finding]:
    """Everything Kai can say about how it has been functioning lately.

    Takes records rather than a store, so it is a pure function of its input
    and can be run against a file, a fixture, or a copy of production without a
    backend anywhere. Sorted by severity, then by subject, so the ordering is
    stable and a diff between two runs means something.

    ## What is deliberately not here

    **Latency drift.** `phase-4.md` §14 lists "slow responses" and it is the
    obvious next critic. Measured on this host's 807 recorded generations, the
    per-hundred median runs 950, 1002, 23, 23, 61, 321, 25, 24 ms - because the
    table mixes a two-token self-check probe with a full answer and carries
    nothing to tell them apart. A window-over-window comparison of that is not
    a signal, it is a random number generator with a severity attached. It
    needs a call *kind* in the schema, which is a change to what is recorded
    rather than to what is read, so it is not this file's to make.
    """
    now = now or datetime.now(checks[0].at.tzinfo if checks else None)
    since = failing_since or {}
    grouped = _by_name(checks)
    newest = max((runs[0].at for runs in grouped.values()), default=now)

    findings: list[Finding] = []
    for name, runs in grouped.items():
        for finding in (
            _could_not_look(name, runs),
            _never_passed(name, runs),
            _fails_often(name, runs),
            _flapping(name, runs),
            _long_broken(name, runs, since.get(name), now),
            _stopped_running(name, runs, newest),
        ):
            if finding is not None:
                findings.append(finding)
    findings.extend(_generations_failing(generations))

    findings.sort(key=lambda f: (RANK[f.severity], f.subject, f.concern))
    log.debug("critique produced %d finding(s)", len(findings))
    return findings
