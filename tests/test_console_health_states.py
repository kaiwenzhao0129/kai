"""Recorded evidence must not turn missing measurements into a green badge."""

from datetime import UTC, datetime, timedelta

from kai.backend.console_page import _health
from kai.backend.routes.console import EMPTY
from kai.backend.schemas import CheckOutcome


def dashboard(*checks, unreadable=False):
    return EMPTY.model_copy(
        update={
            "checks": list(checks),
            "checks_unreadable": unreadable,
        }
    )


def check(verdict="pass", age=0):
    return CheckOutcome(
        name="brain",
        verdict=verdict,
        expected="answers",
        observed="<untrusted> reason",
        at=datetime.now(UTC) - timedelta(hours=age),
    )


def test_empty_and_unreadable_are_distinct():
    assert "not yet checked" in _health(dashboard())
    assert "checks unavailable" in _health(dashboard(unreadable=True))
    assert "pill ok" not in _health(dashboard())


def test_skipped_is_not_a_pass_and_its_reason_is_escaped():
    page = _health(dashboard(check("skipped")))
    assert "1 skipped" in page
    assert "&lt;untrusted&gt; reason" in page
    assert "pill ok" not in page


def test_fresh_pass_and_failure_have_different_badges():
    assert "pill ok" in _health(dashboard(check()))
    assert "1 fail" in _health(dashboard(check("fail")))


def test_fresh_result_does_not_make_an_old_pass_current():
    page = _health(dashboard(check(), check(age=6)))
    assert "stale (last pass)" in page
    assert "1 stale" in page
    assert "pill ok" not in page
