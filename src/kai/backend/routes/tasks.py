"""Task endpoints."""

from __future__ import annotations

from datetime import time, timedelta

from fastapi import APIRouter, Query

from kai.backend.deps import SchedulerDep, TasksDep
from kai.backend.schemas import (
    CreateTaskRequest,
    TaskAttemptRecord,
    TaskResponse,
)
from kai.tasks import Retry, Schedule, Task, TaskState, Trigger

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _time_of_day(value: str | None) -> time | None:
    """Parse `HH:MM`. `None` passes through; anything else is a fault.

    Splatting a generator into `time()` hid the arity: three colon-separated
    parts would have been an unrelated TypeError about `tzinfo`, a long way
    from the malformed string that caused it.
    """
    if not value:
        return None
    parts = value.split(":")
    if len(parts) != 2:
        raise ValueError(f"a time of day must be HH:MM, got {value!r}")
    hour, minute = (int(part) for part in parts)
    return time(hour, minute)


def _to_schema(task: Task) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        name=task.name,
        action=task.action,
        arguments=task.arguments,
        schedule=task.schedule.describe(),
        trigger=task.schedule.trigger.value,
        state=task.state.value,
        next_due=task.next_due,
        last_run=task.last_run,
        last_outcome=task.last_outcome.value if task.last_outcome else None,
        retry_attempts=task.retry.attempts,
        attempts=[
            TaskAttemptRecord(
                at=a.at,
                attempt=a.attempt,
                outcome=a.outcome.value,
                detail=a.detail,
                duration_ms=round(a.duration_ms, 1) if a.duration_ms else None,
                trace=a.trace,
            )
            for a in task.attempts
        ],
    )


def _schedule_from(request: CreateTaskRequest) -> Schedule:
    """Turn the request's flat fields into a schedule.

    Flat rather than a nested object because exactly one of them applies, and a
    nested shape would invite sending two and wondering which wins. `Schedule`
    itself rejects the wrong combination, so this is a translation and not a
    second validator.
    """
    trigger = Trigger(request.trigger)
    return Schedule(
        trigger=trigger,
        at=request.at,
        every=(
            timedelta(minutes=request.every_minutes)
            if request.every_minutes is not None
            else None
        ),
        daily_at=_time_of_day(request.daily_at),
        event=request.event,
    )


@router.post("", response_model=TaskResponse, summary="Schedule something")
def create(
    request: CreateTaskRequest, tasks: TasksDep, scheduler: SchedulerDep
) -> TaskResponse:
    """Create a task. The action must already be registered.

    Checked here rather than at first run: a task naming an action that does not
    exist would otherwise sit in the list looking scheduled and fail silently at
    three in the morning.
    """
    scheduler.registry.get(request.action)  # raises if unknown
    return _to_schema(
        tasks.create(
            name=request.name,
            action=request.action,
            arguments=request.arguments,
            schedule=_schedule_from(request),
            retry=Retry(
                attempts=request.retry_attempts,
                backoff_seconds=request.retry_backoff_seconds,
            ),
        )
    )


@router.get("", response_model=list[TaskResponse], summary="What is scheduled")
def index(tasks: TasksDep, state: TaskState | None = None) -> list[TaskResponse]:
    """Soonest first. Event-triggered tasks have no clock and come last."""
    return [_to_schema(task) for task in tasks.list(state=state)]


@router.get("/actions", response_model=list[str], summary="What a task may do")
def actions(scheduler: SchedulerDep) -> list[str]:
    return scheduler.registry.names()


@router.get("/{task_id}", response_model=TaskResponse)
def show(task_id: int, tasks: TasksDep) -> TaskResponse:
    return _to_schema(tasks.get(task_id))


@router.post("/{task_id}/enable", response_model=TaskResponse)
def enable(task_id: int, tasks: TasksDep) -> TaskResponse:
    return _to_schema(tasks.enable(task_id))


@router.post("/{task_id}/disable", response_model=TaskResponse)
def disable(task_id: int, tasks: TasksDep) -> TaskResponse:
    """Stop future runs.

    Does **not** stop a run already in flight - Python cannot kill a thread. The
    governor's wall clock bounds what is running; this bounds what happens next.
    """
    return _to_schema(tasks.disable(task_id))


@router.post("/{task_id}/run", response_model=TaskResponse, summary="Run it now")
def run_now(task_id: int, tasks: TasksDep, scheduler: SchedulerDep) -> TaskResponse:
    """Execute immediately, without waiting for the schedule.

    Counts as a real attempt and moves the schedule on, because a "test run"
    that behaves differently from the real thing tests nothing.
    """
    return _to_schema(scheduler.run(tasks.get(task_id)))


@router.post(
    "/events/{event}", response_model=list[TaskResponse], summary="Fire an event"
)
def fire(event: str, scheduler: SchedulerDep) -> list[TaskResponse]:
    return [_to_schema(task) for task in scheduler.fire(event)]


@router.delete("/{task_id}", summary="Forget a task")
def delete(task_id: int, tasks: TasksDep) -> dict[str, bool]:
    return {"deleted": tasks.delete(task_id)}


@router.get(
    "/{task_id}/attempts",
    response_model=list[TaskAttemptRecord],
    summary="What it did, and when",
)
def attempts(
    task_id: int, tasks: TasksDep, limit: int = Query(default=20, ge=1, le=200)
) -> list[TaskAttemptRecord]:
    return _to_schema(tasks.get(task_id)).attempts[:limit]
