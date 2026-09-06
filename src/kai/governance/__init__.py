"""Governance - the ceilings on what Kai may do, and the record of what it did.

**This module must not contain** tools, models, or any knowledge of what a
particular action means. It answers two questions and nothing else: *may this
happen now*, and *write down that it did*.

## What it does not change

The permission model is Module 6's and stays exactly as it is - `READ`,
`WRITE`, `DANGEROUS`, with every write confirmed by a fingerprint-bound
single-use token. This module adds no tier and no bypass. The guarantee is still
one sentence:

    No text the model read can cause a write.

Governance sits *outside* that: it can refuse something the permission model
would have allowed, and it can never allow something the permission model
refused. A policy layer that could only ever say yes would be decoration.

## The execution ceiling, stated honestly

`Governor.run` gives a tool a wall clock and stops waiting when it expires. What
it does **not** do is stop the tool.

Python cannot kill a thread. A tool that hangs keeps its thread and whatever it
was holding - a socket, a file handle, a lock - for as long as it likes, and the
only thing the ceiling guarantees is that the *caller* is released. That matters
a great deal: inside an agent loop a hung tool used to hang the entire run, and
now it costs one step. But a machine slowly filling with stuck threads is a real
outcome and pretending otherwise would be worse than not having the ceiling.

The timeout is logged as `TIMED_OUT` rather than as a failure, because "we
stopped waiting" and "it failed" are different facts and only one of them is
known.

## The stop switch is persisted

If somebody halts Kai and the process then dies, it must come back halted. A
stop undone by a crash is not a stop. It also refuses `READ`, which is a
deliberate choice: an emergency stop means *do nothing*, and a halt with
exceptions is a halt somebody has to reason about at exactly the moment they
have no attention to spare.

Specification: `specs/19-governance.md`
"""

from __future__ import annotations

import contextvars
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import UTC, datetime, timedelta
from typing import TypeVar

from kai.config import Config, MemoryConfig
from kai.errors import EmergencyStopError, ExecutionTimeoutError, RateLimitError
from kai.governance.models import Event, Limits, Outcome, Refusal, Stop
from kai.governance.store import Store
from kai.logging import get_logger

__all__ = [
    "Governor",
    "Limits",
    "Event",
    "Outcome",
    "Refusal",
    "Stop",
    "NAME",
    "SPEC",
]

NAME = "governance"
SPEC = "specs/19-governance.md"

log = get_logger(__name__)

T = TypeVar("T")

WINDOW = timedelta(minutes=1)


class Governor:
    """Decides whether an action may proceed, and records that it did."""

    def __init__(self, store: Store, limits: Limits | None = None) -> None:
        self._store = store
        self._limits = limits if limits is not None else Limits()
        # One worker per call, created on demand and shut down with the
        # governor. Not a bounded pool: a pool that runs out of workers would
        # make a hung tool block the next caller, which is the failure the
        # timeout exists to prevent.
        self._pool = ThreadPoolExecutor(thread_name_prefix="kai-tool")

    @classmethod
    def from_config(cls, config: Config | MemoryConfig, **kwargs) -> Governor:
        section = config.memory if isinstance(config, Config) else config
        return cls(Store(section.path), **kwargs)

    @classmethod
    def in_memory(cls, **kwargs) -> Governor:
        return cls(Store(":memory:"), **kwargs)

    def close(self) -> None:
        # Not `wait=True`: shutting down must not block on the very thing the
        # timeout already gave up on.
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._store.close()

    @property
    def limits(self) -> Limits:
        return self._limits

    # -- the stop switch --------------------------------------------------

    @property
    def stopped(self) -> bool:
        return self._store.stop_state().active

    def stop_state(self) -> Stop:
        return self._store.stop_state()

    def stop(self, reason: str = "", by: str = "user") -> Stop:
        state = self._store.set_stop(True, reason or None, by)
        log.warning("EMERGENCY STOP engaged by %s: %s", by, reason or "no reason given")
        return state

    def resume(self, by: str = "user") -> Stop:
        state = self._store.set_stop(False, None, by)
        log.warning("emergency stop released by %s", by)
        return state

    # -- the gate ---------------------------------------------------------

    def authorise(self, tool: str, permission: str) -> None:
        """Raise if this call may not proceed. Records the refusal if so.

        Called before the work, and before any confirmation is consumed, so a
        refusal here never spends a token the user granted.
        """
        state = self._store.stop_state()
        if state.active:
            self._refuse(tool, permission, Refusal.STOPPED, state.reason)
            raise EmergencyStopError(
                "Kai is stopped"
                + (f": {state.reason}" if state.reason else "")
                + ". Release it before anything can run."
            )

        since = datetime.now(UTC) - WINDOW
        overall = self._store.count_since(since)
        if overall >= self._limits.per_minute:
            self._refuse(tool, permission, Refusal.RATE_LIMIT, "overall")
            raise RateLimitError(
                f"more than {self._limits.per_minute} tool calls in a minute"
            )

        for_tool = self._store.count_since(since, tool)
        if for_tool >= self._limits.per_minute_per_tool:
            self._refuse(tool, permission, Refusal.RATE_LIMIT, tool)
            raise RateLimitError(
                f"more than {self._limits.per_minute_per_tool} calls to "
                f"{tool!r} in a minute"
            )

    def run(
        self, tool: str, permission: str, work: Callable[[], T], summary: str = ""
    ) -> T:
        """Run something under a wall clock, and write down what happened.

        Every path through here logs exactly once. A tool that ran and is not in
        the audit log is the one outcome this module exists to make impossible.
        """
        started = time.monotonic()
        # Run the tool in a *copy* of the caller's context, not a bare thread.
        #
        # A worker thread starts with an empty `contextvars` context, so
        # anything ambient to the request - the current trace, and since Module
        # 26 the conversation a plan should be attributed to - silently reverts
        # to its default the moment execution crosses this boundary. Silently is
        # the problem: the tool still runs, still succeeds, and records the
        # wrong thing.
        future = self._pool.submit(contextvars.copy_context().run, work)
        try:
            result = future.result(timeout=self._limits.timeout_seconds)
        except FutureTimeout:
            elapsed = (time.monotonic() - started) * 1000
            # Not cancelled - it is already running and cannot be. See the
            # module docstring; this is a fact about Python, not a shortcut.
            log.warning(
                "%s exceeded %.0fs and was abandoned; its thread is still alive",
                tool,
                self._limits.timeout_seconds,
            )
            self._store.append(
                tool=tool,
                permission=permission,
                outcome=Outcome.TIMED_OUT,
                reason=f"still running after {self._limits.timeout_seconds}s",
                duration_ms=elapsed,
                arguments=summary,
            )
            raise ExecutionTimeoutError(
                f"{tool!r} did not finish within {self._limits.timeout_seconds}s"
            ) from None
        except Exception as exc:
            self._record(tool, permission, False, str(exc), started, summary)
            raise

        self._record(tool, permission, True, None, started, summary)
        return result

    # -- reading ----------------------------------------------------------

    def events(self, **criteria) -> list[Event]:
        """Filterable by tool, outcome, or `trace_id` - the last being the join
        `docs/governance.md` said was missing."""
        return self._store.events(**criteria)

    def rate(self, tool: str | None = None) -> int:
        """Attempts in the last minute. What a status page wants."""
        return self._store.count_since(datetime.now(UTC) - WINDOW, tool)

    # -- internals --------------------------------------------------------

    def _refuse(
        self, tool: str, permission: str, why: Refusal, detail: str | None
    ) -> None:
        log.warning("refused %s (%s): %s", tool, permission, why.value)
        self._store.append(
            tool=tool,
            permission=permission,
            outcome=Outcome.REFUSED,
            ok=False,
            reason=f"{why.value}: {detail}" if detail else why.value,
        )

    def _record(
        self,
        tool: str,
        permission: str,
        ok: bool,
        reason: str | None,
        started: float,
        summary: str,
    ) -> None:
        self._store.append(
            tool=tool,
            permission=permission,
            outcome=Outcome.ALLOWED,
            ok=ok,
            reason=reason,
            duration_ms=(time.monotonic() - started) * 1000,
            arguments=summary,
        )
