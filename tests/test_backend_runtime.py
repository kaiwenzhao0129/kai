"""Module 23: the lifecycle, and the three things it used to get wrong.

Every test here corresponds to something that was verified broken before it was
fixed - a startup that failed halfway leaving stores open, one failing `close()`
abandoning the nine after it, and a `/health` whose type admitted a single value.
They are written as regressions rather than as a description of a design, because
that is what they are.
"""

from __future__ import annotations

import logging

import pytest

from kai.backend.runtime import Runtime
from kai.errors import MemoryError as KaiMemoryError


class _Store:
    """Something with the shape of a store: it can be closed, and it knows."""

    def __init__(self, name: str, *, fails: bool = False) -> None:
        self.name = name
        self.closed = False
        self._fails = fails

    def close(self) -> None:
        if self._fails:
            raise RuntimeError(f"{self.name} will not close")
        self.closed = True


# -- ownership ---------------------------------------------------------------


def test_an_injected_component_is_never_closed():
    """The caller handed it in, so the caller closes it.

    The rule used to be written twice, a hundred lines apart - once at
    construction and once at shutdown - and keeping the two lists in agreement
    was a thing a person had to remember.
    """
    runtime = Runtime()
    mine = _Store("caller's")

    held = runtime.own("memory", mine, lambda: _Store("built"))

    assert held is mine
    assert runtime.stop() == []
    assert mine.closed is False


def test_a_built_component_is_always_closed():
    runtime = Runtime()
    built = runtime.own("memory", None, lambda: _Store("built"))

    runtime.stop()

    assert built.closed is True


def test_a_component_with_no_teardown_is_still_held():
    """Not everything is a store. A tool manager has nothing to close and still
    has to be registered, or `/health` cannot see it."""
    runtime = Runtime()
    runtime.own("tools", None, lambda: object(), closer=None)

    assert "tools" in runtime
    assert runtime.stop() == []


# -- a failed startup --------------------------------------------------------


def test_a_failure_partway_tears_down_what_was_already_built():
    """The defect: teardown lived after `yield`, so a module raising during
    construction meant nothing built before it was ever closed."""
    runtime = Runtime()
    first = runtime.own("memory", None, lambda: _Store("first"))
    second = runtime.own("planner", None, lambda: _Store("second"))

    def explode() -> _Store:
        raise RuntimeError("disk on fire")

    with pytest.raises(RuntimeError):
        runtime.own("knowledge", None, explode)

    assert first.closed is True
    assert second.closed is True


def test_the_error_that_escapes_is_the_original_one():
    """Not one from the cleanup. What went wrong is more useful than what went
    wrong while tidying up after it."""
    runtime = Runtime()
    runtime.own("memory", None, lambda: _Store("stubborn", fails=True))

    def explode() -> _Store:
        raise RuntimeError("disk on fire")

    with pytest.raises(RuntimeError, match="disk on fire"):
        runtime.own("knowledge", None, explode)


def test_nothing_is_left_registered_after_a_failed_startup():
    runtime = Runtime()
    runtime.own("memory", None, lambda: _Store("first"))
    with pytest.raises(RuntimeError):
        runtime.own("knowledge", None, lambda: (_ for _ in ()).throw(RuntimeError("x")))

    assert len(runtime) == 0


# -- shutdown ----------------------------------------------------------------


def test_one_failing_close_does_not_abandon_the_rest():
    """The defect, exactly: teardown was a straight-line sequence, so the first
    close to raise meant the remaining nine never ran.

    Backwards, because a store that will not close is the case where the others
    most need closing.
    """
    runtime = Runtime()
    early = runtime.own("memory", None, lambda: _Store("early"))
    stubborn = runtime.own("planner", None, lambda: _Store("stubborn", fails=True))
    late = runtime.own("diary", None, lambda: _Store("late"))

    failures = runtime.stop()

    assert early.closed is True
    assert late.closed is True
    assert stubborn.closed is False
    assert [name for name, _ in failures] == ["planner"]


def test_teardown_failures_are_reported_not_swallowed(caplog):
    """A shutdown where three stores would not close and nothing said so is how
    a corrupt database gets found a week later by somebody else."""
    runtime = Runtime()
    runtime.own("planner", None, lambda: _Store("stubborn", fails=True))

    with caplog.at_level(logging.ERROR):
        failures = runtime.stop()

    assert len(failures) == 1
    assert any("could not close planner" in r.message for r in caplog.records)


def test_teardown_runs_in_reverse_order_of_construction():
    """Construction order is dependency order. The scheduler is built after the
    stores it queries, so it has to stop before they close."""
    runtime = Runtime()
    order: list[str] = []
    for name in ("memory", "planner", "scheduler"):
        runtime.hold(name, object(), close=lambda n=name: order.append(n))

    runtime.stop()

    assert order == ["scheduler", "planner", "memory"]


def test_stopping_twice_is_harmless():
    runtime = Runtime()
    built = runtime.own("memory", None, lambda: _Store("built"))
    runtime.stop()
    assert runtime.stop() == []
    assert built.closed is True


# -- reporting ---------------------------------------------------------------


def test_a_component_with_no_check_is_reported_working():
    """Most components have no question to ask. A store is open until the
    runtime closes it, and the runtime knows when it did that."""
    runtime = Runtime()
    runtime.own("memory", None, lambda: _Store("built"))
    assert runtime.failing() == []


def test_a_dead_worker_is_reported():
    runtime = Runtime()
    runtime.hold("scheduler", object(), check=lambda: False)
    assert runtime.failing() == ["scheduler"]


def test_a_check_that_raises_is_a_failing_check(caplog):
    """The caller is a health endpoint. It has nowhere to put an exception."""
    runtime = Runtime()
    runtime.hold("scheduler", object(), check=lambda: 1 / 0)

    with caplog.at_level(logging.ERROR):
        assert runtime.failing() == ["scheduler"]


def test_state_names_what_is_owned():
    runtime = Runtime()
    runtime.own("mine", None, lambda: _Store("built"))
    runtime.own("theirs", _Store("injected"), lambda: _Store("built"))

    owned = {s.name: s.owned for s in runtime.state()}

    assert owned == {"mine": True, "theirs": False}


# -- through the app ---------------------------------------------------------


def test_health_is_ok_and_names_nothing(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["failing"] == []


def test_health_reports_a_dead_worker(client):
    """`/health` used to be `Literal["ok"]` - a type that could not express a
    problem, returned without consulting anything."""
    runtime = client.app.state.runtime
    runtime.hold("scheduler", object(), check=lambda: False)

    body = client.get("/health").json()

    assert body["status"] == "degraded"
    assert body["failing"] == ["scheduler"]


def test_health_contacts_no_model(client):
    """It is polled by a supervisor. It must stay cheap on both paths."""
    adapter = client.app.state.brain._adapter
    before = getattr(adapter, "calls", None)

    client.get("/health")
    client.app.state.runtime.hold("scheduler", object(), check=lambda: False)
    client.get("/health")

    assert getattr(adapter, "calls", None) == before


def test_every_state_attribute_survived_the_refactor(client):
    """This module changes how things are held, not what holds them."""
    state = client.app.state
    for name in [
        "config",
        "brain",
        "memory",
        "diary",
        "device",
        "tools",
        "personality",
        "planner",
        "runs",
        "nodes",
        "router",
        "brains",
        "selector",
        "speech",
        "knowledge",
        "events",
        "vision",
        "skills",
        "governor",
        "tasks",
        "scheduler",
        "outbound",
        "recorder",
        "runtime",
    ]:
        assert hasattr(state, name), f"app.state.{name} went missing"


def test_a_backend_that_fails_to_start_leaves_no_store_open(config, monkeypatch):
    """The defect in the place it actually happens.

    A full disk, a corrupt database, or a bad path in `.env` arrives as an
    exception partway down a list of twenty constructors. Before Module 23 the
    teardown lived after `yield`, so everything opened before the failure stayed
    open - handles, connections, and a lock on the database.
    """
    from fastapi.testclient import TestClient

    from kai.backend.app import create_app
    from kai.brain import Brain
    from kai.brain.adapters.echo import EchoAdapter
    from kai.knowledge import Knowledge

    def explode(*_args, **_kwargs):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(Knowledge, "from_config", classmethod(explode))
    app = create_app(config=config, brain=Brain(EchoAdapter(model="m")))

    with pytest.raises(RuntimeError, match="disk on fire"), TestClient(app):
        pass

    assert len(app.state.runtime) == 0
    # The store the runtime built before the failure is shut, not merely
    # forgotten: reading from it now raises rather than returning a row.
    with pytest.raises(KaiMemoryError):
        app.state.memory.count()
