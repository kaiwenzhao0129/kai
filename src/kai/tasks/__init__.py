"""Tasks - what Kai does later, and again.

**This module must not contain** the things a task does. It owns *when*: what a
schedule is, when the next occurrence falls, how many retries are left, and what
happened last time. Executing anything requires a brain, tools and an
orchestrator, so it belongs to the backend (`kai/backend/scheduler.py`), exactly
as the agent loop does.

## Not the planner

| | planner | tasks |
|---|---|---|
| answers | what should I do | when should it happen |
| lifetime | until the goal is met | until somebody deletes it |
| repeats | no | usually |
| exists without a goal | no | yes - "back up nightly" is not a goal |

A plan is a decomposition. A task is an alarm clock attached to one.

## A task names an action, never code

`action` is a key into a registry the backend owns. Nothing here can be handed a
callable, and nothing here evaluates a string. A task that could name arbitrary
code would be a configuration file with `exec()` in it, reachable by anything
that can write a task row - which after Module 13 includes a model, indirectly.

Specification: `specs/17-tasks.md`
"""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from kai.config import Config, MemoryConfig
from kai.errors import TaskNotFoundError
from kai.logging import get_logger
from kai.tasks import schedule as scheduling
from kai.tasks.models import (
    Attempt,
    Outcome,
    Retry,
    Schedule,
    Task,
    TaskState,
    Trigger,
)
from kai.tasks.store import Store

__all__ = [
    "Tasks",
    "Task",
    "TaskState",
    "Schedule",
    "Trigger",
    "Retry",
    "Outcome",
    "Attempt",
    "scheduling",
    "NAME",
    "SPEC",
]

NAME = "tasks"
SPEC = "specs/17-tasks.md"

log = get_logger(__name__)

MAX_NAME = 80


class Tasks:
    """Owns tasks and their position in time. Runs nothing."""

    def __init__(self, store: Store) -> None:
        self._store = store

    @classmethod
    def from_config(cls, config: Config | MemoryConfig) -> Tasks:
        section = config.memory if isinstance(config, Config) else config
        return cls(Store(section.path))

    @classmethod
    def in_memory(cls) -> Tasks:
        return cls(Store(":memory:"))

    def close(self) -> None:
        self._store.close()

    # -- reading ----------------------------------------------------------

    def get(self, task_id: int) -> Task:
        task = self._store.get(task_id)
        if task is None:
            raise TaskNotFoundError(f"no task with id {task_id}")
        return task

    def by_name(self, name: str) -> Task | None:
        return self._store.by_name(name)

    def list(self, *, state: TaskState | None = None) -> builtins.list[Task]:
        """Soonest first, with the clockless event tasks last."""
        return self._store.list(state)

    def due(self, now: datetime | None = None) -> builtins.list[Task]:
        return self._store.due(now or scheduling.local_now())

    def for_event(self, event: str) -> builtins.list[Task]:
        return self._store.for_event(event)

    # -- writing ----------------------------------------------------------

    def create(
        self,
        *,
        name: str,
        action: str,
        schedule: Schedule,
        arguments: Mapping[str, Any] | None = None,
        retry: Retry | None = None,
    ) -> Task:
        name = name.strip()
        if not name or len(name) > MAX_NAME:
            raise ValueError(f"a task name must be 1-{MAX_NAME} characters")
        if self._store.by_name(name) is not None:
            raise ValueError(f"a task called {name!r} already exists")
        if not action.strip():
            raise ValueError("a task must name an action")

        task_id = self._store.create(
            name=name,
            action=action.strip(),
            arguments=arguments or {},
            schedule=schedule,
            retry=retry or Retry(),
            next_due=scheduling.first_due(schedule),
        )
        log.info("task %r created: %s", name, schedule.describe())
        return self.get(task_id)

    def set_state(self, task_id: int, state: TaskState) -> Task:
        task = self.get(task_id)
        self._store.set_state(task.id, state)
        log.info("task %r is now %s", task.name, state.value)
        return self.get(task.id)

    def enable(self, task_id: int) -> Task:
        return self.set_state(task_id, TaskState.ACTIVE)

    def disable(self, task_id: int) -> Task:
        """Stop future runs.

        Does **not** stop a run already in flight. Python cannot kill a thread
        (`docs/governance.md`), so what is running finishes or hits the
        governor's wall clock. Saying otherwise would be a comfortable lie about
        a switch somebody reaches for when they are worried.
        """
        return self.set_state(task_id, TaskState.DISABLED)

    def delete(self, task_id: int) -> bool:
        task = self.get(task_id)
        log.info("task %r deleted", task.name)
        return self._store.delete(task.id)

    # -- advancing --------------------------------------------------------

    def record(
        self,
        task_id: int,
        *,
        attempt: int,
        outcome: Outcome,
        detail: str = "",
        duration_ms: float | None = None,
        trace: str | None = None,
    ) -> None:
        """Write down one execution. Does not move the schedule."""
        self._store.add_attempt(
            task_id,
            attempt=attempt,
            outcome=outcome,
            detail=detail,
            duration_ms=duration_ms,
            trace=trace,
        )

    def reschedule(
        self, task_id: int, outcome: Outcome, now: datetime | None = None
    ) -> Task:
        """Move a task to its next occurrence after an attempt finished.

        A `once` task disables itself: it has happened, and leaving it active
        with no future date makes "what is scheduled" a list containing things
        that will never run again.

        Failing does not stop the clock. A nightly backup that failed tonight
        should try again tomorrow rather than stay broken until somebody
        notices - so the state becomes `failing`, which is visible, and the next
        occurrence is scheduled anyway.
        """
        now = now or scheduling.local_now()
        task = self.get(task_id)
        served = task.next_due or now
        upcoming = scheduling.next_due(task.schedule, served, now)

        self._store.set_schedule_position(
            task.id, next_due=upcoming, last_run=now, last_outcome=outcome
        )
        if task.schedule.trigger is Trigger.ONCE:
            self._store.set_state(task.id, TaskState.DISABLED)
        elif outcome is Outcome.FAILED:
            self._store.set_state(task.id, TaskState.FAILING)
        elif outcome is Outcome.OK and task.state is TaskState.FAILING:
            self._store.set_state(task.id, TaskState.ACTIVE)
        return self.get(task.id)

    def defer(self, task_id: int, seconds: float) -> Task:
        """Push the next occurrence back, for a retry backoff."""
        now = scheduling.local_now()
        from datetime import timedelta

        self._store.set_schedule_position(
            task_id, next_due=now + timedelta(seconds=seconds)
        )
        return self.get(task_id)
