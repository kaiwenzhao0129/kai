"""Which of five states Kai is in, read off the checks it already recorded.

`health()` answers a dashboard's question - a tally, and which checks are red.
That is the right shape for a page and the wrong shape for a sentence, because
it collapses the distinction this file exists to keep:

    healthy       checks ran, recently, and everything passed
    failing       a check is red, and how long it has been red
    unavailable   a check could not run at all - no model, no memory, tools off
    unknown       nothing has ever run, or the last run is too old to mean
                  anything
    (and "I cannot read my own checks", which is unknown with a reason)

**The two that were missing are the two that matter.** A `SKIPPED` verdict is
not a pass - `brain-answers-quickly` skips precisely when there are no
generations to measure, which is what a dead model server looks like - and an
empty store is not a clean bill of health. Both used to read as "nothing is
wrong", which is a confident claim from no evidence, in the one part of the
system whose whole job is to notice that something is.

Deliberately no reasoning and no writes, like `critique.py`: this takes what
the store returned and classifies it. Nothing here runs a check.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from kai.observability.models import CheckResult, Verdict

__all__ = ["STALE_AFTER", "Condition", "Failure", "assess"]

STALE_AFTER = timedelta(hours=3)
"""How old the newest check result may be before it means nothing.

The self-check runs every thirty minutes by default, so this is six missed
ticks. The same reasoning as `KAI_BACKUP_MAX_AGE_HOURS`: one missed tick is a
machine that was busy, six is a pattern - and the pattern that produces it is a
scheduler thread that died, which leaves the last verdicts sitting in the
database looking current for as long as anybody cares to read them.
"""

OBSERVED_CHARS = 200
"""Of what a check observed. These strings are composed in `checks.py` from
literals and measurements, so they are short by construction; this bounds the
one that is not."""


@dataclass(frozen=True, slots=True)
class Failure:
    """One check that is not passing, and what it said."""

    name: str
    observed: str = ""
    since: datetime | None = None
    """When it started. `None` for an unavailable check: `failing_since` tracks
    FAIL, and a check that cannot run has not started failing."""

    def rendered(self) -> str:
        when = f", since {self.since:%Y-%m-%d %H:%M}" if self.since is not None else ""
        said = f": {self.observed.strip()[:OBSERVED_CHARS]}" if self.observed else ""
        return f"{self.name} is failing{when}{said}"

    def rendered_unavailable(self) -> str:
        said = f": {self.observed.strip()[:OBSERVED_CHARS]}" if self.observed else ""
        return f"{self.name} could not run{said}"


@dataclass(frozen=True, slots=True)
class Condition:
    """What Kai's own instruments currently say about Kai."""

    ran: int = 0
    failing: tuple[Failure, ...] = ()
    unavailable: tuple[Failure, ...] = ()
    last_run: datetime | None = None
    stale: bool = False
    unreadable: bool = False
    """The store itself could not be read. Unknown, with a reason - and the one
    state that is about Kai's ability to introspect rather than about Kai."""

    @property
    def known(self) -> bool:
        """Whether anything here is worth believing."""
        return not self.unreadable and self.ran > 0 and not self.stale

    @property
    def healthy(self) -> bool:
        """Checks ran, recently, and every one of them passed."""
        return self.known and not self.failing and not self.unavailable

    @property
    def wrong(self) -> bool:
        """Something is actually wrong, as opposed to unmeasured."""
        return bool(self.failing or self.unavailable)

    def lines(self, limit: int | None = None) -> list[str]:
        """Everything worth saying, including *not knowing*. For the tool.

        Asked how it is, Kai must not claim health it has not measured - so an
        empty database and an unreadable store are answers here, not silence.
        """
        if self.unreadable:
            return [
                "- you cannot read your own checks just now, so you do not know "
                "whether anything is wrong"
            ]
        if self.ran == 0:
            return [
                "- no check has run yet, so you do not know whether anything is "
                "wrong - say that rather than saying you are fine"
            ]
        if self.stale and not self.wrong:
            # Nothing is red, and nothing here is recent enough to mean it.
            # Unknown rather than healthy, and the tool must say which.
            return [
                f"- your checks stopped running{self._when()}, so you do not know "
                "whether anything is wrong now"
            ]
        return self.faults(limit)

    def faults(self, limit: int | None = None) -> list[str]:
        """Only what is actually wrong. For the context block.

        The difference from `lines` is deliberate and is the whole of how this
        stays unintrusive. A turn is not the place to announce that Kai has not
        measured itself lately: nothing is wrong, so nothing is said, and the
        ordinary conversation stays ordinary. When somebody *asks*, the tool
        answers with `lines` and is honest about the gap.
        """
        out = [f"- {failure.rendered()}" for failure in self.failing]
        out += [f"- {failure.rendered_unavailable()}" for failure in self.unavailable]
        if limit is not None and len(out) > limit:
            remainder = len(out) - limit
            out = out[:limit] + [f"- and {remainder} other check(s) not passing"]
        if out and self.stale:
            # Only alongside something, and phrased as doubt about it rather
            # than as a finding of its own: stale verdicts are not wrong, they
            # are unbelievable, and the model has to be told which. Alone it
            # says nothing a turn needs, which is why `lines` handles that case
            # and this does not.
            out.append(
                f"- your checks stopped running{self._when()}, so none of the "
                "above is necessarily still true"
            )
        return out

    def _when(self) -> str:
        return (
            f" (last run {self.last_run:%Y-%m-%d %H:%M})"
            if self.last_run is not None
            else ""
        )


def assess(
    latest: Sequence[CheckResult],
    failing_since: Callable[[str], datetime | None],
    now: datetime,
) -> Condition:
    """Classify the latest verdicts. Reads nothing and writes nothing.

    `latest` is one indexed read (`Store.latest_checks`), and `failing_since` is
    called only for checks that are actually red - so the ordinary case, a
    machine where everything passes, costs exactly one query.
    """
    failing = tuple(
        Failure(
            name=check.name,
            observed=check.observed or "",
            since=failing_since(check.name),
        )
        for check in latest
        if check.verdict is Verdict.FAIL
    )
    unavailable = tuple(
        Failure(name=check.name, observed=check.observed or "")
        for check in latest
        if check.verdict is Verdict.SKIPPED
    )
    last_run = max((check.at for check in latest), default=None)
    return Condition(
        ran=len(latest),
        failing=failing,
        unavailable=unavailable,
        last_run=last_run,
        stale=last_run is not None and (now - last_run) > STALE_AFTER,
    )
