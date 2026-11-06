"""The loop that notices a task is due and runs it.

Follows `nightly.py`, which proved the shape: a daemon thread, `Event.wait`
rather than `sleep`, and a loop in which nothing may take the backend down.

## Sequential, on purpose

One task at a time. Kai's realistic task count is single digits and the
alternative - a pool - buys parallelism nobody needs in exchange for two tasks
racing on the same file with no way to reason about it. The cost is honest and
written down: a long task delays the next one.

## What the stop switch does here

If Kai is stopped, the tick does nothing at all. No task runs, nothing is
recorded, and **`next_due` does not move**. That last part is the important one:
a stopped Kai that kept advancing schedules would silently skip every occurrence
of every task for as long as it was halted, and quietly losing work is a worse
failure than obviously not doing it.

So a task due during a stop simply waits, and runs **once** when Kai resumes -
not once for each occurrence it slept through.
"""

from __future__ import annotations

import threading
import time as clock
from datetime import datetime
from typing import Any

from kai.backend.actions import Context, Registry
from kai.errors import KaiError
from kai.logging import get_logger
from kai.observability import trace
from kai.tasks import Outcome, Task, Tasks, scheduling

log = get_logger(__name__)

TICK_SECONDS = 30.0
"""How often the clock is consulted.

Not how precise a schedule is - it is the granularity of lateness. Thirty
seconds is far below the one-minute floor a schedule may specify, so no schedule
can be missed by rounding, and it is high enough that an idle Kai is not waking
up constantly to learn there is nothing to do.
"""


class Scheduler:
    """Runs due tasks. Owns no state - `Tasks` holds all of it."""

    def __init__(
        self,
        tasks: Tasks,
        registry: Registry,
        context: Context,
        governor=None,
        tick_seconds: float = TICK_SECONDS,
    ) -> None:
        self._tasks = tasks
        self._registry = registry
        self._context = context
        self._governor = governor
        self._tick = tick_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._running: set[int] = set()
        self._warned_stopped = False

    @property
    def alive(self) -> bool:
        """Whether the background thread is still ticking.

        Reported by `/health`. The loop already swallows a failing tick and
        carries on, so this is not about one task going wrong - it is about the
        case where the thread is gone entirely and every scheduled task has
        silently stopped happening, which nothing could previously observe.
        """
        return self._thread is not None and self._thread.is_alive()

    @property
    def registry(self) -> Registry:
        """The actions a task may name. Read by the routes, so a task can be
        refused at creation rather than at three in the morning."""
        return self._registry

    @property
    def is_stopped(self) -> bool:
        """Whether the global stop switch currently refuses work."""
        return bool(self._governor is not None and self._governor.stopped)

    def invoke_action(self, name: str, arguments: dict[str, Any]) -> str:
        """Run a named registered action outside the schedule, honoring stop."""
        if self.is_stopped:
            raise RuntimeError("Kai is stopped")
        return str(self._registry.get(name)(arguments, self._context))

    # -- the loop ---------------------------------------------------------

    def start(self) -> threading.Event:
        """Begin ticking in the background. Returns the switch that stops it."""
        if self._thread is not None:
            return self._stop

        def loop() -> None:
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:  # pragma: no cover - defensive
                    log.exception("a scheduler tick failed; carrying on")
                if self._stop.wait(self._tick):
                    return

        self._thread = threading.Thread(target=loop, name="kai-scheduler", daemon=True)
        self._thread.start()
        log.info("scheduler started, ticking every %.0fs", self._tick)
        return self._stop

    def shutdown(self, timeout: float = 5.0) -> None:
        """Stop ticking, and wait for a tick already in flight.

        The wait is the point. Setting the flag and returning leaves a thread
        running against stores the caller is about to close, and the failure is
        `sqlite3.ProgrammingError: Cannot operate on a closed database` from a
        daemon thread during shutdown - which surfaces as an unrelated test
        failing, on CI, sometimes.

        Bounded rather than indefinite: a task that will not finish must not
        stop the backend exiting. What is running keeps running as a daemon
        thread and dies with the process, which is the same honesty
        `docs/tasks.md` states about cancellation.
        """
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                log.warning(
                    "a scheduled task did not finish within %.0fs of shutdown; "
                    "leaving it to die with the process",
                    timeout,
                )
        self._thread = None

    def tick(self, now: datetime | None = None) -> list[Task]:
        """Run whatever is due. Returns the tasks that were attempted."""
        if self._halted():
            return []
        self._warned_stopped = False

        now = now or scheduling.local_now()
        attempted = []
        for task in self._tasks.due(now):
            if task.id in self._running:
                # Still going from a previous tick. Skipping is right: the
                # alternative is two copies of a slow task overlapping, which is
                # how a backup corrupts what it is backing up.
                self._tasks.record(
                    task.id,
                    attempt=1,
                    outcome=Outcome.SKIPPED,
                    detail="the previous run has not finished",
                )
                continue
            attempted.append(self.run(task))
        return attempted

    def _halted(self) -> bool:
        if self._governor is None or not self._governor.stopped:
            return False
        if not self._warned_stopped:
            log.warning("Kai is stopped; no scheduled task will run")
            self._warned_stopped = True
        return True

    # -- one task ---------------------------------------------------------

    def run(self, task: Task) -> Task:
        """Execute one task once, record it, and move its schedule.

        Checks the stop switch itself rather than trusting its caller to have
        done it. `tick` and `fire` check first as an optimisation - they skip a
        query - but "run this now" arrives straight from a route, and a halt
        that any one entry point can walk around is not a halt. Defence in depth
        is the correct shape for a switch somebody reaches for when worried.

        A refusal is recorded and the schedule does **not** move, so the task
        stays due and runs when Kai resumes.
        """
        if self._governor is not None and self._governor.stopped:
            state = self._governor.stop_state()
            self._tasks.record(
                task.id,
                attempt=_attempt_number(task),
                outcome=Outcome.REFUSED,
                detail=f"Kai is stopped: {state.reason or 'no reason given'}",
            )
            log.warning("task #%s not run: Kai is stopped", task.id)
            return self._tasks.get(task.id)

        attempt = _attempt_number(task)
        trace_id = trace.new_id("task")
        started = clock.monotonic()
        self._running.add(task.id)

        try:
            with trace.scope(trace_id):
                action = self._registry.get(task.action)
                detail = action(task.arguments, self._context)
            outcome, detail = Outcome.OK, str(detail)
        except KaiError as exc:
            outcome, detail = Outcome.FAILED, f"{type(exc).__name__}: {exc}"
            log.warning(
                "task #%s attempt %d failed: %s",
                task.id,
                attempt,
                type(exc).__name__,
            )
        except Exception as exc:  # noqa: BLE001 - a task is arbitrary work
            outcome, detail = Outcome.FAILED, f"{type(exc).__name__}: {exc}"
            log.error(
                "task #%s attempt %d raised %s",
                task.id,
                attempt,
                type(exc).__name__,
            )
        finally:
            self._running.discard(task.id)

        elapsed = (clock.monotonic() - started) * 1000
        self._tasks.record(
            task.id,
            attempt=attempt,
            outcome=outcome,
            detail=detail,
            duration_ms=elapsed,
            trace=trace_id,
        )

        if outcome is Outcome.FAILED and attempt < task.retry.attempts:
            delay = task.retry.delay_for(attempt)
            log.info(
                "task #%s retrying in %.0fs (attempt %d of %d)",
                task.id,
                delay,
                attempt + 1,
                task.retry.attempts,
            )
            return self._tasks.defer(task.id, delay)

        log.info("task #%s %s", task.id, outcome.value)
        return self._tasks.reschedule(task.id, outcome)

    # -- events -----------------------------------------------------------

    def fire(self, event: str) -> list[Task]:
        """Run every task waiting on a named event.

        Events are raised by whatever noticed - a node coming back, a run
        finishing. Nothing polls for them, which is why an event task has no
        `next_due` and never appears in "what is coming up".
        """
        if self._halted():
            return []
        listeners = self._tasks.for_event(event)
        if listeners:
            log.info("event fired, waking %d task(s)", len(listeners))
        return [self.run(task) for task in listeners if task.id not in self._running]


def _attempt_number(task: Task) -> int:
    """Which attempt at the *current occurrence* this is, counting from one.

    Derived from the recorded attempts rather than held in memory, so a restart
    mid-backoff does not hand somebody a fresh retry budget and start the whole
    sequence again.

    `last_run` is the boundary between occurrences, and getting that wrong is
    not cosmetic. Counting every failure ever recorded means a task that
    exhausted its retries once is permanently at attempt four - it would give up
    instantly on every future occurrence, having never retried again. `defer`
    deliberately does not touch `last_run`, so a backoff stays inside its own
    occurrence while a reschedule closes it.

    A REFUSED attempt never counts. Being blocked by the stop switch is not the
    task failing, and spending a retry on it would let a five-minute halt
    exhaust a budget the task never got to use.
    """
    boundary = task.last_run
    used = 0
    for record in task.attempts:  # newest first
        if boundary is not None and record.at <= boundary:
            break  # belongs to an occurrence that is already closed
        if record.outcome is Outcome.REFUSED:
            continue
        if record.outcome is not Outcome.FAILED:
            break
        used += 1
    return used + 1


def build_context(app_state: Any) -> Context:
    """Gather the parts an action might want out of the application state."""
    from kai.backend.orchestrator import Orchestrator

    def part(name: str):
        return getattr(app_state, name, None)

    parts = {
        name: part(name)
        for name in (
            "brain",
            "memory",
            "tools",
            "nodes",
            "personality",
            "diary",
            "recorder",
            "governor",
            "planner",
            "runs",
            "outbound",
            "config",
            # For `consolidate_memory`, which teaches the graph what it distils.
            "knowledge",
            # For `voice-keeps-up`, which speaks a line to time it.
            "voice",
            # For `language-holds`, which needs to know a persona's policy.
            "persona",
            # Module 24's door, so an action that needs a model asks through it
            # rather than reaching for `brain.ask` - which `self_advice` does,
            # and which `test_no_new_unrouted_caller_appears` would otherwise
            # catch it doing.
            "interface",
            # For `speak_up`: who is watching, what she feels, where the line
            # goes, and the pinned knowledge.
            "device",
            "mood",
            "said",
            "tasks",
            # For `consolidate_memory` while the uncensored model is loaded:
            # it distils with that model rather than waiting (nightly.py).
            "brains",
            "consolidation_status",
        )
    }
    if parts["brain"] and parts["tools"] and parts["planner"] and parts["runs"]:
        parts["orchestrator"] = Orchestrator(
            parts["brain"], parts["tools"], parts["planner"], parts["runs"]
        )
    return Context(parts)


FIRST_RUN_DELAY_SECONDS = 60.0
"""How long after startup the first self-check waits.

Long enough that it measures a running system rather than a starting one - the
model loads in ~7 s and the nodes are probed on demand - and short enough that a
backend which came up with no brain says so within the minute rather than within
the interval.
"""

SELF_CHECK_TASK = "self-check"
"""The name Kai's own health task is registered under.

Fixed, because the whole point is that it is found again on the next start
rather than created a second time.
"""


def ensure_self_check(tasks: Tasks, every_minutes: float) -> Task | None:
    """Make sure Kai is asking itself whether it still works.

    Created **only if absent**, and never reconciled afterwards. Configuration
    decides the interval a task starts with; from then on the task is the
    user's. Disable it, reschedule it, delete it - Kai will not put it back or
    argue, because a setting that silently re-enables something somebody turned
    off is a setting nobody can trust.

    The one exception is deletion: a deleted task *is* absent, so it comes back
    on the next restart. Disabling is the way to keep it gone, and
    `docs/observability.md` says so.
    """
    if every_minutes <= 0:
        log.info("scheduled self-check is disabled")
        return None

    existing = tasks.by_name(SELF_CHECK_TASK)
    if existing is not None:
        return existing

    from datetime import timedelta

    from kai.tasks import Retry, Schedule, Trigger

    task = tasks.create(
        name=SELF_CHECK_TASK,
        action="self_check",
        schedule=Schedule(Trigger.EVERY, every=timedelta(minutes=every_minutes)),
        # One attempt. A failing check is the *result*, not an error to retry -
        # retrying "the model did not answer" three times with backoff would
        # record the same finding three times and delay it by three minutes.
        retry=Retry(attempts=1),
    )

    # Not immediately, which is what an interval task normally does. A health
    # check running during startup measures a system that is still starting,
    # and a boot-time FAIL on every restart is the habit that teaches people to
    # ignore red.
    #
    # A minute, not a full interval. The first version deferred by the whole
    # interval on the strength of a "~50 s to load a cold model" figure that
    # turned out to be wrong - it is ~7 s, measured twice. Waiting half an hour
    # for the first health signal was buying safety at a price that was never
    # real.
    #
    # `POST /tasks/{id}/run` is there for anyone who wants it sooner.
    task = tasks.defer(task.id, FIRST_RUN_DELAY_SECONDS)
    log.info(
        "self-check scheduled every %g minutes, first run in %gs",
        every_minutes,
        FIRST_RUN_DELAY_SECONDS,
    )
    return task


CONSOLIDATE_TASK = "consolidate-memory"
"""The name memory consolidation is registered under, found again on restart."""


def ensure_consolidation(tasks: Tasks, every_minutes: float) -> Task | None:
    """Make sure finished conversations are distilled during the day too.

    The same contract as `ensure_self_check`: created only if absent, never
    reconciled. Disable the task to keep it off; deleting it brings it back.
    """
    if every_minutes <= 0:
        log.info("daytime memory consolidation is disabled; it waits for the night")
        return None

    existing = tasks.by_name(CONSOLIDATE_TASK)
    if existing is not None:
        return existing

    from datetime import timedelta

    from kai.tasks import Retry, Schedule, Trigger

    task = tasks.create(
        name=CONSOLIDATE_TASK,
        action="consolidate_memory",
        schedule=Schedule(Trigger.EVERY, every=timedelta(minutes=every_minutes)),
        # One attempt: a run that found Kai busy, or nothing settled, is not an
        # error, and a model that failed one conversation leaves it owed for the
        # next run anyway.
        retry=Retry(attempts=1),
    )
    task = tasks.defer(task.id, FIRST_RUN_DELAY_SECONDS)
    log.info("memory consolidation scheduled every %g minutes", every_minutes)
    return task
