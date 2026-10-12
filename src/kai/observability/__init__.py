"""Observability - what Kai did, which model did it, and whether Kai still works.

**This module must not contain** reasoning, tools, or anything that acts. It
watches. Everything here is either a record of something another module did, or
a question asked about the assembled system from outside it.

## The gap it closes

Three places already knew part of the story and none of them joined up:
`/governance/audit` had the actions, `/runs` had the intentions, `/nodes` had
the machines. `docs/governance.md` stated the consequence plainly - an auditor
looking at a `write_file` could not tell which run asked for it.

A trace id closes that. One value, set at the boundary and carried out of band
(`trace.py`), stamped on every audited action and every generation. Ask for one
trace and the whole story comes back.

## Why generations are recorded at all

`Completion` carries the model, the duration, the token counts and the backend's
own prompt measurement, and every one of them used to be discarded the moment
the response was sent. "Which model answered, and is it getting slower" had no
answer, which made every question about drift unanswerable too.

The brain does not import this module - it takes an observer callable, exactly
as memory takes a summariser and the diary takes its sources. The backend wires
the two together and neither learns about the other.

Specification: `specs/20-observability.md`
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from kai.config import Config, MemoryConfig
from kai.logging import get_logger
from kai.observability import trace
from kai.observability.checks import BUILTIN, Check, Outcome
from kai.observability.critique import WINDOW, Finding, review
from kai.observability.models import CheckResult, Generation, Verdict
from kai.observability.state import Condition, assess
from kai.observability.store import Store

__all__ = [
    "Recorder",
    "Condition",
    "Generation",
    "CheckResult",
    "Check",
    "Outcome",
    "Verdict",
    "BUILTIN",
    "trace",
    "NAME",
    "SPEC",
]

NAME = "observability"
SPEC = "specs/20-observability.md"

log = get_logger(__name__)


class Recorder:
    """Writes down what happened, and can ask Kai whether it still works."""

    def __init__(
        self,
        store: Store,
        node: str = "local",
        checks: Sequence[Check] = BUILTIN,
    ) -> None:
        self._store = store
        self._node = node
        self._checks = tuple(checks)

    @classmethod
    def from_config(cls, config: Config | MemoryConfig, **kwargs) -> Recorder:
        if isinstance(config, Config):
            kwargs.setdefault("node", config.nodes.local_name)
            section = config.memory
        else:
            section = config
        return cls(Store(section.path), **kwargs)

    @classmethod
    def in_memory(cls, **kwargs) -> Recorder:
        return cls(Store(":memory:"), **kwargs)

    def close(self) -> None:
        self._store.close()

    def for_node(self, node: str) -> Recorder:
        """A recorder that files generations against a different node.

        The store, the checks and the connection are shared - this is a label,
        not a second recorder. Module 22 routes a request to a machine, and
        without this every generation would still be recorded as having happened
        locally, which turns the `node` column into a constant and the question
        "what is the second machine actually serving" into one the data cannot
        answer.
        """
        if node == self._node:
            return self
        return type(self)(self._store, node, self._checks)

    # -- recording --------------------------------------------------------

    def observe(self, completion) -> None:
        """Record one generation. Wired into the brain as its observer.

        Never raises. Observability that can break the thing it observes is a
        liability, and a dropped measurement is a much smaller problem than a
        failed answer.
        """
        try:
            self._store.add_generation(
                model=getattr(completion, "model", "?"),
                node=self._node,
                trace=trace.current(),
                duration_ms=(
                    completion.duration_s * 1000
                    if getattr(completion, "duration_s", None) is not None
                    else None
                ),
                tokens=getattr(completion, "tokens", None),
                prompt_tokens=getattr(completion, "prompt_tokens", None),
            )
        except Exception:  # noqa: BLE001 - see the docstring
            log.exception("could not record a generation; continuing")

    def record_failure(self, model: str, error: str) -> None:
        """A generation that raised. Recorded so a broken model is visible as a
        rate rather than as an absence."""
        try:
            self._store.add_generation(
                model=model,
                node=self._node,
                trace=trace.current(),
                ok=False,
                error=error[:500],
            )
        except Exception:  # noqa: BLE001
            log.exception("could not record a failure; continuing")

    # -- reading ----------------------------------------------------------

    def generations(self, **criteria) -> list[Generation]:
        return self._store.generations(**criteria)

    def summary(self, minutes: int = 60) -> list[dict]:
        """Per model: calls, average and worst duration, failures."""
        return self._store.generation_summary(
            datetime.now(UTC) - timedelta(minutes=minutes)
        )

    def checks(self, **criteria) -> list[CheckResult]:
        return self._store.checks(**criteria)

    def latest_checks(self) -> list[CheckResult]:
        return self._store.latest_checks()

    def critique(self, *, generations: int = 200) -> list[Finding]:
        """What Kai can say about how it has been functioning lately.

        Reads only. `specs/phase-4.md` §14 is explicit that this stage
        generates findings and changes nothing, and the way that stays true is
        that `critique.py` contains no write at all - this method gathers the
        history and hands it over.

        Fetched per check name rather than as one flat page, because the checks
        do not run at the same rate and a shared limit would silently judge a
        frequent check on a hundred runs and a rare one on four.
        """
        checks: list[CheckResult] = []
        failing: dict[str, datetime] = {}
        for name in self._store.check_names_seen():
            checks.extend(self._store.checks(name=name, limit=WINDOW))
            when = self._store.failing_since(name)
            if when is not None:
                failing[name] = when
        return review(
            checks,
            self._store.generations(limit=generations),
            failing_since=failing,
            now=datetime.now(UTC),
        )

    def health(self) -> dict[str, Any]:
        """The tally, and how long anything has been broken.

        What a dashboard needs in one line. `failing_since` is the part that
        matters: a check reported as failing says something is wrong, and a
        check failing *since yesterday morning* says the thing that broke it
        was the reboot.
        """
        latest = self._store.latest_checks()
        failing = [c for c in latest if c.verdict is Verdict.FAIL]
        return {
            "checks": len(latest),
            "passing": sum(1 for c in latest if c.verdict is Verdict.PASS),
            "failing": len(failing),
            "skipped": sum(1 for c in latest if c.verdict is Verdict.SKIPPED),
            "last_run": max((c.at for c in latest), default=None),
            "oldest_run": min((c.at for c in latest), default=None),
            "failures": [
                {
                    "name": check.name,
                    "observed": check.observed,
                    "since": self._store.failing_since(check.name),
                }
                for check in failing
            ],
        }

    def condition(self) -> Condition:
        """Which of the five states Kai is in. One indexed read.

        `health()` answers a dashboard; this answers a sentence. The
        difference is the two states a tally cannot express - a check that
        could not run, and a database nothing has written to yet - both of
        which used to read as "nothing is wrong". See
        `kai/observability/state.py`.
        """
        return assess(
            self._store.latest_checks(), self._store.failing_since, datetime.now(UTC)
        )

    def failing_since(self, name: str):
        return self._store.failing_since(name)

    @property
    def check_names(self) -> tuple[str, ...]:
        return tuple(check.name for check in self._checks)

    # -- evaluating -------------------------------------------------------

    def evaluate(
        self, parts: Mapping[str, Any], only: str | None = None
    ) -> list[CheckResult]:
        """Run the behavioural checks and record what they found.

        `parts` is the assembled Kai - brain, memory, tools, nodes, personality.
        Passed as a mapping rather than as arguments because a check should be
        able to want something this module has never heard of, and adding one
        should not mean changing this signature.

        A check that raises is a FAIL rather than an exception: the suite exists
        to report on a system that may be broken, so it has to survive one.
        """
        selected = [c for c in self._checks if only is None or c.name == only]
        if only is not None and not selected:
            raise KeyError(f"no check named {only!r}")

        results = []
        with trace.scope(trace.new_id("eval")):
            for check in selected:
                started = time.monotonic()
                try:
                    outcome = check.run(dict(parts))
                except Exception as exc:  # noqa: BLE001 - see the docstring
                    log.exception("check %s raised", check.name)
                    outcome = Outcome(
                        Verdict.FAIL,
                        check.describes,
                        f"the check itself raised {type(exc).__name__}: {exc}",
                    )
                elapsed = (time.monotonic() - started) * 1000
                self._store.add_check(
                    name=check.name,
                    verdict=outcome.verdict,
                    expected=outcome.expected,
                    observed=outcome.observed,
                    duration_ms=elapsed,
                )
                log.info(
                    "check %s: %s (%s)",
                    check.name,
                    outcome.verdict.value.upper(),
                    outcome.observed[:80],
                )
                results.append(self._store.checks(name=check.name, limit=1)[0])
        return results
