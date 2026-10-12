"""`/health` should know what the checks know.

On 2026-09-12 the eGPU dropped off the USB4 bus, Ollama exited, and Kai could
not answer anything for thirty hours. `brain-answers` failed every thirty
minutes throughout and ntfy delivered every one of those notifications.

`/health` said `ok` the whole time, because no *component* had died — every
background thread was running perfectly, with nothing to run against.

`HealthResponse` had already written down why that is wrong: *"A green light
wired to nothing is worse than no light, because it is believed."*
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from kai.backend.routes.system import _stale
from kai.observability import Verdict


def fail_a_check(client, name: str = "brain-answers") -> None:
    client.app.state.recorder._store.add_check(  # noqa: SLF001
        name=name,
        verdict=Verdict.FAIL,
        expected="the model returns a non-empty answer",
        observed="ollama at qwen3:14b is configured and not answering",
    )


def pass_a_check(client, name: str = "brain-answers") -> None:
    client.app.state.recorder._store.add_check(  # noqa: SLF001
        name=name, verdict=Verdict.PASS, expected="it answers", observed="ready"
    )


# -- the incident --------------------------------------------------------------


def test_a_failing_check_degrades_health(client) -> None:
    """The regression, in one test. Threads alive, nothing to run against."""
    fail_a_check(client)

    body = client.get("/health").json()

    assert body["status"] == "degraded"
    assert body["checks_failing"] == ["brain-answers"]
    # No *component* died, which is exactly why this went unnoticed.
    assert body["failing"] == []


def test_it_says_since_when(client) -> None:
    """Something is wrong says little. Wrong since yesterday morning says the
    reboot did it."""
    fail_a_check(client)

    body = client.get("/health").json()

    assert body["failing_since"] is not None


def test_a_passing_check_leaves_it_ok(client) -> None:
    pass_a_check(client)

    body = client.get("/health").json()

    assert body["status"] == "ok"
    assert body["checks_failing"] == []


def test_recovery_clears_it(client) -> None:
    """`latest_checks` is the most recent result per name, so a check that
    passes again must stop counting. Otherwise the light never goes green and
    people stop looking at it."""
    fail_a_check(client)
    assert client.get("/health").json()["status"] == "degraded"

    pass_a_check(client)

    assert client.get("/health").json()["status"] == "ok"


def test_components_and_checks_are_reported_apart(client) -> None:
    """They answer different questions: is the thread alive, and does the
    assembled thing behave. Both feed `status`, so a supervisor watching only
    that flips either way."""
    client.app.state.runtime.hold("scheduler", object(), check=lambda: False)
    fail_a_check(client)

    body = client.get("/health").json()

    assert body["failing"] == ["scheduler"]
    assert body["checks_failing"] == ["brain-answers"]
    assert body["status"] == "degraded"


# -- it must stay the liveness endpoint ----------------------------------------


def test_it_still_contacts_no_model(client) -> None:
    """A supervisor polls this every few seconds. Reading recorded results is
    one indexed query; generating an answer is not."""
    adapter = client.app.state.brain._adapter  # noqa: SLF001
    before = len(getattr(adapter, "seen", []))

    fail_a_check(client)
    client.get("/health")

    assert len(getattr(adapter, "seen", [])) == before


def test_it_never_raises(client) -> None:
    """A health check that 500s because its own store is unavailable has
    answered the question in the least useful way possible."""

    class Broken:
        def health(self):
            raise RuntimeError("the recorder is gone")

    client.app.state.recorder = Broken()

    body = client.get("/health").json()

    assert body["status"] == "degraded"
    assert body["checks_state"] == "unavailable"
    assert body["checks_error"] == "Could not read recorded checks"
    assert body["checks_failing"] == []


# -- watching the watcher ------------------------------------------------------


def request_with(every_minutes: float):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                config=SimpleNamespace(
                    self_check=SimpleNamespace(every_minutes=every_minutes)
                )
            )
        )
    )


def test_checks_that_stopped_running_are_a_failure() -> None:
    """A check that has not run is not a check that passed. Frozen results
    would report yesterday's health forever."""
    long_ago = datetime.now(UTC) - timedelta(hours=6)

    said = _stale(request_with(30), {"last_run": long_ago})

    assert said is not None
    assert "have not run" in said


def test_a_restart_does_not_trip_it() -> None:
    """Three times the interval, so the gap between boot and the first pass is
    not reported as a fault. A red light that is usually wrong is ignored."""
    recent = datetime.now(UTC) - timedelta(minutes=40)

    assert _stale(request_with(30), {"last_run": recent}) is None


def test_never_having_run_is_not_stale() -> None:
    """A fresh install legitimately has no results, and calling that broken is
    how people learn to ignore the light."""
    assert _stale(request_with(30), {"last_run": None}) is None


def test_disabling_self_checks_disables_the_staleness_alarm() -> None:
    """`every_minutes = 0` turns the suite off deliberately. Complaining that a
    thing you switched off is not running is noise."""
    long_ago = datetime.now(UTC) - timedelta(days=2)

    assert _stale(request_with(0), {"last_run": long_ago}) is None


def test_stale_checks_degrade_health(client) -> None:
    pass_a_check(client)
    row = client.app.state.recorder._store  # noqa: SLF001
    with row._write() as connection:  # noqa: SLF001
        connection.execute(
            "UPDATE check_results SET at = ?",
            ((datetime.now(UTC) - timedelta(days=1)).isoformat(),),
        )

    body = client.get("/health").json()

    assert body["status"] == "degraded"
    assert body["stale"] is not None


def test_a_fresh_check_does_not_hide_an_old_one():
    assert (
        _stale(
            request_with(30),
            {
                "last_run": datetime.now(UTC),
                "oldest_run": datetime.now(UTC) - timedelta(days=1),
            },
        )
        is not None
    )


def test_skipped_and_unmeasured_checks_are_not_reported_as_passing(client):
    assert client.get("/health").json()["checks_state"] == "unknown"
    client.app.state.recorder._store.add_check(
        name="brain-answers-quickly",
        verdict=Verdict.SKIPPED,
        expected="recent speed",
        observed="no generations",
    )
    body = client.get("/health").json()
    assert body["checks_state"] == "skipped"
    assert body["checks_skipped"] == 1
    assert body["checks_last_run"] is not None
