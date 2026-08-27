"""Governance.

Two things are being checked. That the ceilings hold, and that the record of
them holding is durable and honest - including about what it cannot do.
"""

from __future__ import annotations

import time
from dataclasses import replace

import pytest

from kai.errors import (
    ConfirmationRequiredError,
    EmergencyStopError,
    ExecutionTimeoutError,
    RateLimitError,
)
from kai.governance import Governor, Limits, Outcome
from kai.governance.store import Store
from kai.tools import Permission, build_manager


@pytest.fixture
def governor():
    built = Governor.in_memory()
    yield built
    built.close()


@pytest.fixture
def quick():
    """Small ceilings, so a test does not have to make sixty calls."""
    built = Governor.in_memory(
        limits=Limits(timeout_seconds=0.25, per_minute=4, per_minute_per_tool=2)
    )
    yield built
    built.close()


# -- the audit log -----------------------------------------------------------


def test_a_successful_call_is_recorded(governor):
    governor.run("read_file", "read", lambda: "contents", "read_file path=x")
    event = governor.events()[0]
    assert event.tool == "read_file"
    assert event.outcome is Outcome.ALLOWED
    assert event.ok is True
    assert event.duration_ms is not None
    assert event.arguments == "read_file path=x"


def test_a_failing_call_is_recorded_with_why(governor):
    def boom():
        raise RuntimeError("disk on fire")

    with pytest.raises(RuntimeError):
        governor.run("write_file", "write", boom)

    event = governor.events()[0]
    assert event.outcome is Outcome.ALLOWED, "it was permitted; it then failed"
    assert event.ok is False
    assert "disk on fire" in event.reason


def test_a_refusal_is_recorded_as_carefully_as_a_success(quick):
    quick.stop("testing")
    with pytest.raises(EmergencyStopError):
        quick.authorise("read_file", "read")

    event = quick.events()[0]
    assert event.outcome is Outcome.REFUSED
    assert event.ok is False
    assert "stopped" in event.reason


def test_the_log_can_be_filtered(governor):
    governor.run("a", "read", lambda: 1)
    governor.run("b", "read", lambda: 1)
    assert len(governor.events(tool="a")) == 1
    assert len(governor.events()) == 2
    assert governor.events(outcome=Outcome.REFUSED) == []


def test_the_log_is_newest_first(governor):
    governor.run("first", "read", lambda: 1)
    governor.run("second", "read", lambda: 1)
    assert [e.tool for e in governor.events()] == ["second", "first"]


def test_there_is_no_way_to_edit_or_delete_an_entry():
    """An audit entry that can be rewritten is a story, not a record.

    Asserted on the interface rather than on SQLite, which would happily do it:
    the point is that nothing in Kai has a method to reach for.
    """
    forbidden = {"update", "delete", "edit", "clear", "purge", "truncate"}
    assert not forbidden & set(dir(Store))


def test_the_log_survives_a_restart(tmp_path):
    path = tmp_path / "kai.db"
    first = Governor(Store(path))
    first.run("read_file", "read", lambda: 1)
    first.close()

    second = Governor(Store(path))
    assert [e.tool for e in second.events()] == ["read_file"]
    second.close()


# -- the stop switch ---------------------------------------------------------


def test_stopping_refuses_reads_too(quick):
    """An emergency stop means do nothing. A halt with exceptions is a halt
    somebody has to reason about when they have no attention to spare."""
    quick.stop("something is wrong")
    with pytest.raises(EmergencyStopError):
        quick.authorise("read_file", Permission.READ.value)


def test_the_reason_reaches_whoever_hits_the_wall(quick):
    quick.stop("mid-migration")
    with pytest.raises(EmergencyStopError, match="mid-migration"):
        quick.authorise("read_file", "read")


def test_a_stop_survives_a_restart(tmp_path):
    """A stop undone by a crash is not a stop."""
    path = tmp_path / "kai.db"
    first = Governor(Store(path))
    first.stop("halt", by="nick")
    first.close()

    second = Governor(Store(path))
    assert second.stopped is True
    assert second.stop_state().reason == "halt"
    assert second.stop_state().by == "nick"
    second.close()


def test_resuming_lets_work_through_again(quick):
    quick.stop("testing")
    quick.resume()
    assert quick.stopped is False
    quick.authorise("read_file", "read")


def test_resuming_is_recorded_as_the_state_changing(quick):
    assert quick.stop_state().active is False
    quick.stop("x")
    assert quick.stop_state().at is not None
    quick.resume()
    assert quick.stop_state().at is None


# -- rate limits -------------------------------------------------------------


def test_one_tool_can_be_limited_while_the_budget_is_healthy(quick):
    """Catches a loop hammering one thing before the global ceiling notices."""
    for _ in range(2):
        quick.authorise("read_file", "read")
        quick.run("read_file", "read", lambda: 1)

    with pytest.raises(RateLimitError, match="read_file"):
        quick.authorise("read_file", "read")

    # A different tool is unaffected: the per-tool ceiling is per tool.
    quick.authorise("list_directory", "read")


def test_the_overall_ceiling_applies_across_tools(quick):
    for name in ("a", "b", "c", "d"):
        quick.run(name, "read", lambda: 1)
    with pytest.raises(RateLimitError, match="tool calls in a minute"):
        quick.authorise("e", "read")


def test_being_refused_does_not_reset_the_budget(quick):
    """Otherwise a caller could hammer a limit forever by being refused."""
    for name in ("a", "b", "c", "d"):
        quick.run(name, "read", lambda: 1)
    with pytest.raises(RateLimitError):
        quick.authorise("e", "read")
    with pytest.raises(RateLimitError):
        quick.authorise("f", "read")
    assert quick.rate() >= 6


def test_the_rate_is_readable(governor):
    assert governor.rate() == 0
    governor.run("a", "read", lambda: 1)
    assert governor.rate() == 1
    assert governor.rate("a") == 1
    assert governor.rate("b") == 0


# -- the execution ceiling ---------------------------------------------------


def test_a_hanging_tool_releases_its_caller(quick):
    with pytest.raises(ExecutionTimeoutError, match="did not finish"):
        quick.run("slow", "read", lambda: time.sleep(30))


def test_a_timeout_is_not_recorded_as_a_failure(quick):
    """ "We stopped waiting" and "it failed" are different facts, and only one
    of them is known."""
    with pytest.raises(ExecutionTimeoutError):
        quick.run("slow", "read", lambda: time.sleep(30))

    event = quick.events()[0]
    assert event.outcome is Outcome.TIMED_OUT
    assert event.ok is None, "nobody knows whether it worked"


def test_a_timeout_does_not_block_the_next_caller(quick):
    """The pool is unbounded for this reason: a hung tool must not queue."""
    with pytest.raises(ExecutionTimeoutError):
        quick.run("slow", "read", lambda: time.sleep(30))
    assert quick.run("quick", "read", lambda: "fine") == "fine"


def test_limits_must_be_sane():
    with pytest.raises(ValueError):
        Limits(timeout_seconds=0)
    with pytest.raises(ValueError):
        Limits(per_minute=0)


# -- integration with the permission gate ------------------------------------


@pytest.fixture
def governed(config, tmp_path, quick):
    return build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        governor=quick,
    )


def test_a_governed_read_is_logged(governed, quick, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    governed.execute("read_file", {"path": str(tmp_path / "a.txt")})
    assert quick.events()[0].tool == "read_file"


def test_a_stop_blocks_the_tool_manager(governed, quick, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    quick.stop("halt")
    with pytest.raises(EmergencyStopError):
        governed.execute("read_file", {"path": str(tmp_path / "a.txt")})


def test_a_refusal_does_not_spend_a_confirmation(governed, quick, tmp_path):
    """The user granted that token for something they still want to happen."""
    target = tmp_path / "new.txt"
    args = {"path": str(target), "content": "hi"}

    with pytest.raises(ConfirmationRequiredError) as issued:
        governed.execute("write_file", args)
    token = issued.value.token

    quick.stop("halt")
    with pytest.raises(EmergencyStopError):
        governed.execute("write_file", args, confirmation=token)
    assert not target.exists()

    quick.resume()
    governed.execute("write_file", args, confirmation=token)
    assert target.read_text() == "hi", "the token survived the refusal"


def test_governance_is_optional(config, tmp_path):
    """Every caller before Module 19 passed no governor, and still works."""
    manager = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,))
    )
    (tmp_path / "a.txt").write_text("hello")
    assert manager.execute("read_file", {"path": str(tmp_path / "a.txt")}).ok


def test_governance_cannot_permit_what_permission_refuses(governed, tmp_path):
    """A policy layer that could only say yes would be decoration."""
    target = tmp_path / "new.txt"
    with pytest.raises(ConfirmationRequiredError):
        governed.execute("write_file", {"path": str(target), "content": "hi"})
    assert not target.exists()
