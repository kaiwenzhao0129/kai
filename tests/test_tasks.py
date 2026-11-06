"""The task engine.

Most of these pass a moment in rather than waiting for one. Schedule arithmetic
that can only be tested by sleeping is schedule arithmetic nobody tests, and the
interesting cases - a machine that was off for three days, a retry budget that
must reset - are exactly the ones you cannot wait for.
"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

import pytest

from kai.backend.actions import Context, Registry
from kai.backend.scheduler import Scheduler
from kai.errors import TaskNotFoundError, UnknownActionError
from kai.governance import Governor
from kai.tasks import Outcome, Retry, Schedule, Tasks, TaskState, Trigger
from kai.tasks.schedule import first_due, local_now, next_due


@pytest.fixture
def tasks():
    built = Tasks.in_memory()
    yield built
    built.close()


@pytest.fixture
def scheduler(tasks):
    def make(actions=None, governor=None):
        registry = Registry(actions or {"noop": lambda a, c: "did nothing"})
        return Scheduler(tasks, registry, Context({}), governor=governor)

    return make


def _every(minutes=10):
    return Schedule(Trigger.EVERY, every=timedelta(minutes=minutes))


# -- schedules ---------------------------------------------------------------


def test_an_interval_task_is_due_immediately():
    """One that waited ten minutes before its first run looks broken for ten."""
    now = datetime(2026, 8, 25, 14, 0).astimezone()
    assert first_due(_every(), now) == now


def test_an_interval_is_measured_from_the_scheduled_time():
    """Measuring from completion turns a 10-minute schedule into a 14-minute one
    as soon as the job takes four minutes."""
    served = datetime(2026, 8, 25, 14, 0).astimezone()
    finished = served + timedelta(minutes=4)
    assert next_due(_every(), served, finished).minute == 10


def test_a_missed_schedule_collapses_rather_than_replaying():
    """A laptop closed for three hours must not wake up and run eighteen times."""
    served = datetime(2026, 8, 25, 14, 0).astimezone()
    back = served + timedelta(hours=3)
    upcoming = next_due(_every(), served, back)
    assert upcoming > back
    assert upcoming - back <= timedelta(minutes=10)


def test_a_daily_task_lands_on_the_next_local_occurrence():
    now = datetime(2026, 8, 25, 14, 0).astimezone()
    due = first_due(Schedule(Trigger.DAILY, daily_at=time(3, 0)), now)
    assert (due.hour, due.minute) == (3, 0)
    assert due.day == 26, "today's 03:00 has passed"


def test_an_event_task_has_no_clock():
    """Giving it a plausible date would put it in 'what is coming up'."""
    assert first_due(Schedule(Trigger.ON_EVENT, event="node-online")) is None


def test_a_schedule_must_carry_what_its_trigger_needs():
    with pytest.raises(ValueError, match="daily_at"):
        Schedule(Trigger.DAILY)
    with pytest.raises(ValueError, match="event"):
        Schedule(Trigger.ON_EVENT)


def test_an_interval_below_a_minute_is_refused():
    """Below the tick interval it could not be honoured anyway."""
    with pytest.raises(ValueError, match="at least a minute"):
        Schedule(Trigger.EVERY, every=timedelta(seconds=5))


# -- the register ------------------------------------------------------------


def test_a_task_records_its_schedule_in_words(tasks):
    task = tasks.create(name="backup", action="noop", schedule=_every(60))
    assert task.schedule.describe() == "every 60 minutes"


def test_names_are_unique(tasks):
    tasks.create(name="backup", action="noop", schedule=_every())
    with pytest.raises(ValueError, match="already exists"):
        tasks.create(name="backup", action="noop", schedule=_every())


def test_event_tasks_are_listed_last(tasks):
    tasks.create(
        name="on-node",
        action="noop",
        schedule=Schedule(Trigger.ON_EVENT, event="node-online"),
    )
    tasks.create(name="poll", action="noop", schedule=_every())
    assert [t.name for t in tasks.list()] == ["poll", "on-node"]


def test_an_unknown_task_is_an_error(tasks):
    with pytest.raises(TaskNotFoundError):
        tasks.get(4242)


def test_a_task_survives_a_restart(tmp_path):
    from kai.tasks.store import Store

    path = tmp_path / "kai.db"
    first = Tasks(Store(path))
    first.create(name="backup", action="noop", schedule=_every(60))
    first.close()

    second = Tasks(Store(path))
    assert [t.name for t in second.list()] == ["backup"]
    second.close()


# -- running -----------------------------------------------------------------


def test_a_due_task_runs_and_moves_on(tasks, scheduler):
    task = tasks.create(name="poll", action="noop", schedule=_every())
    scheduler().tick()

    after = tasks.get(task.id)
    assert after.last_outcome is Outcome.OK
    assert after.attempts[0].detail == "did nothing"
    assert after.next_due > local_now()


def test_task_diagnostics_omit_name_and_result(tasks, scheduler, caplog):
    name = "synthetic private reminder topic"
    result = "synthetic private action result"
    with caplog.at_level(logging.INFO):
        task = tasks.create(name=name, action="noop", schedule=_every())
        scheduler(actions={"noop": lambda arguments, context: result}).run(task)
    assert name not in caplog.text
    assert result not in caplog.text


def test_every_run_is_traced(tasks, scheduler):
    """So docs/observability.md can answer what it actually did."""
    task = tasks.create(name="poll", action="noop", schedule=_every())
    scheduler().tick()
    assert tasks.get(task.id).attempts[0].trace.startswith("task:")


def test_a_once_task_disables_itself(tasks, scheduler):
    """Leaving it active makes 'what is scheduled' list things that never run."""
    task = tasks.create(
        name="one-shot", action="noop", schedule=Schedule(Trigger.ONCE, at=local_now())
    )
    scheduler().tick()

    after = tasks.get(task.id)
    assert after.state is TaskState.DISABLED
    assert after.next_due is None


def test_a_disabled_task_does_not_run(tasks, scheduler):
    task = tasks.create(name="poll", action="noop", schedule=_every())
    tasks.disable(task.id)
    scheduler().tick()
    assert tasks.get(task.id).attempts == ()


def test_an_event_wakes_only_its_listeners(tasks, scheduler):
    listening = tasks.create(
        name="on-node",
        action="noop",
        schedule=Schedule(Trigger.ON_EVENT, event="node-online"),
    )
    other = tasks.create(
        name="on-other",
        action="noop",
        schedule=Schedule(Trigger.ON_EVENT, event="something-else"),
    )
    scheduler().fire("node-online")

    assert len(tasks.get(listening.id).attempts) == 1
    assert tasks.get(other.id).attempts == ()


# -- failure and retry -------------------------------------------------------


def _boom(arguments, context):
    raise RuntimeError("nope")


def test_a_failure_retries_with_backoff(tasks, scheduler):
    task = tasks.create(
        name="flaky", action="boom", schedule=_every(), retry=Retry(attempts=3)
    )
    engine = scheduler({"boom": _boom})
    engine.tick()

    after = tasks.get(task.id)
    assert after.attempts[0].outcome is Outcome.FAILED
    assert 0 < (after.next_due - local_now()).total_seconds() <= 30


def test_exhausting_the_retries_marks_it_failing_but_keeps_the_schedule(
    tasks, scheduler
):
    """A nightly backup that failed tonight should try again tomorrow, not stay
    broken until somebody notices."""
    task = tasks.create(
        name="flaky", action="boom", schedule=_every(), retry=Retry(attempts=2)
    )
    engine = scheduler({"boom": _boom})
    for _ in range(2):
        engine.tick()
        tasks.defer(task.id, -1)

    after = tasks.get(task.id)
    assert after.state is TaskState.FAILING
    assert after.next_due is not None


def test_the_retry_budget_resets_between_occurrences(tasks, scheduler):
    """Counting every failure ever recorded leaves a task permanently at its
    last attempt number - it would give up instantly, forever, having never
    retried again. Found by running it."""
    task = tasks.create(
        name="flaky", action="boom", schedule=_every(), retry=Retry(attempts=2)
    )
    engine = scheduler({"boom": _boom})
    for _ in range(2):
        engine.tick()
        tasks.defer(task.id, -1)
    assert tasks.get(task.id).state is TaskState.FAILING

    engine.tick()
    assert tasks.get(task.id).attempts[0].attempt == 1


def test_recovering_clears_the_failing_state(tasks, scheduler):
    task = tasks.create(name="flaky", action="boom", schedule=_every())
    scheduler({"boom": _boom}).tick()
    tasks.defer(task.id, -1)

    scheduler({"boom": lambda a, c: "fine now"}).tick()
    assert tasks.get(task.id).state is TaskState.ACTIVE


def test_a_task_naming_an_unknown_action_fails_loudly(tasks, scheduler):
    task = tasks.create(name="typo", action="no_such_action", schedule=_every())
    scheduler().tick()
    assert "UnknownActionError" in tasks.get(task.id).attempts[0].detail


def test_the_registry_refuses_an_unknown_action():
    with pytest.raises(UnknownActionError, match="known:"):
        Registry({"noop": lambda a, c: ""}).get("nope")


# -- the stop switch ---------------------------------------------------------


def test_a_stop_halts_the_scheduler(tasks, scheduler):
    governor = Governor.in_memory()
    governor.stop("halt")
    task = tasks.create(name="poll", action="noop", schedule=_every())

    scheduler(governor=governor).tick()
    assert tasks.get(task.id).attempts == ()
    governor.close()


def test_a_stop_does_not_advance_the_schedule(tasks, scheduler):
    """Quietly losing work is worse than obviously not doing it."""
    governor = Governor.in_memory()
    governor.stop("halt")
    task = tasks.create(name="poll", action="noop", schedule=_every())
    was_due = tasks.get(task.id).next_due

    engine = scheduler(governor=governor)
    for _ in range(5):
        engine.tick()
    assert tasks.get(task.id).next_due == was_due

    governor.resume()
    engine.tick()
    assert len(tasks.get(task.id).attempts) == 1, "runs once, not once per tick"
    governor.close()


def test_a_stop_blocks_events_too(tasks, scheduler):
    governor = Governor.in_memory()
    governor.stop("halt")
    task = tasks.create(
        name="on-node",
        action="noop",
        schedule=Schedule(Trigger.ON_EVENT, event="node-online"),
    )
    scheduler(governor=governor).fire("node-online")
    assert tasks.get(task.id).attempts == ()
    governor.close()


def test_running_a_task_directly_still_respects_the_stop(tasks, scheduler):
    """The route calls `run` without going through `tick`."""
    governor = Governor.in_memory()
    governor.stop("halt")
    task = tasks.create(name="poll", action="noop", schedule=_every())
    was_due = tasks.get(task.id).next_due

    after = scheduler(governor=governor).run(tasks.get(task.id))
    assert after.attempts[0].outcome is Outcome.REFUSED
    assert after.next_due == was_due
    governor.close()


def test_a_refusal_does_not_spend_a_retry(tasks, scheduler):
    """A five-minute halt must not exhaust a budget the task never got to use."""
    governor = Governor.in_memory()
    task = tasks.create(
        name="flaky", action="boom", schedule=_every(), retry=Retry(attempts=2)
    )
    engine = scheduler({"boom": _boom}, governor=governor)

    governor.stop("halt")
    engine.run(tasks.get(task.id))
    governor.resume()

    engine.run(tasks.get(task.id))
    assert tasks.get(task.id).attempts[0].attempt == 1
    governor.close()
