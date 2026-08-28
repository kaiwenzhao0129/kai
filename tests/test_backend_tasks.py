"""Task endpoints."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.governance import Governor
from kai.tasks import Tasks
from kai.tools import build_manager


@pytest.fixture
def governor():
    built = Governor.in_memory()
    yield built
    built.close()


@pytest.fixture
def tasks():
    built = Tasks.in_memory()
    yield built
    built.close()


@pytest.fixture
def client(
    config,
    adapter,
    memory,
    personality,
    planner,
    speech,
    diary,
    governor,
    tasks,
    tmp_path,
):
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=build_manager(
            replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
            governor=governor,
        ),
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        governor=governor,
        tasks=tasks,
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _daily(name="backup", **extra):
    return {
        "name": name,
        "action": "noop",
        "trigger": "daily",
        "daily_at": "03:00",
        **extra,
    }


def test_creating_a_daily_task(client):
    body = client.post("/tasks", json=_daily()).json()
    assert body["schedule"] == "daily at 03:00 local"
    assert body["state"] == "active"
    assert body["next_due"] is not None


def test_creating_an_event_task_has_no_due_date(client):
    body = client.post(
        "/tasks",
        json={
            "name": "on-node",
            "action": "noop",
            "trigger": "on_event",
            "event": "node-online",
        },
    ).json()
    assert body["next_due"] is None
    assert "node-online" in body["schedule"]


def test_an_unknown_action_is_refused_at_creation_not_at_3am(client):
    """A task naming a missing action would otherwise sit looking scheduled and
    fail silently in the middle of the night."""
    response = client.post("/tasks", json=_daily(name="typo") | {"action": "nope"})
    assert response.status_code == 422
    assert response.json()["error"] == "UnknownActionError"
    assert "/tasks/actions" in response.json()["hint"]


def test_the_available_actions_are_listed(client):
    actions = client.get("/tasks/actions").json()
    assert "run_goal" in actions
    assert "refresh_nodes" in actions


def test_a_schedule_missing_its_field_is_refused(client):
    response = client.post(
        "/tasks", json={"name": "bad", "action": "noop", "trigger": "daily"}
    )
    assert response.status_code == 422


def test_a_task_can_be_run_on_demand(client):
    created = client.post("/tasks", json=_daily()).json()
    body = client.post(f"/tasks/{created['id']}/run").json()
    assert body["last_outcome"] == "ok"
    assert body["attempts"][0]["trace"].startswith("task:")


def test_disabling_and_enabling(client):
    created = client.post("/tasks", json=_daily()).json()
    assert client.post(f"/tasks/{created['id']}/disable").json()["state"] == "disabled"
    assert client.post(f"/tasks/{created['id']}/enable").json()["state"] == "active"


def test_firing_an_event_runs_its_listeners(client):
    client.post(
        "/tasks",
        json={
            "name": "on-node",
            "action": "noop",
            "trigger": "on_event",
            "event": "node-online",
            "arguments": {"detail": "woken"},
        },
    )
    woken = client.post("/tasks/events/node-online").json()
    assert [t["name"] for t in woken] == ["on-node"]
    assert woken[0]["attempts"][0]["detail"] == "woken"


def test_firing_an_event_nobody_listens_for_is_fine(client):
    assert client.post("/tasks/events/nothing-listens").json() == []


def test_attempts_are_readable(client):
    created = client.post("/tasks", json=_daily()).json()
    client.post(f"/tasks/{created['id']}/run")
    attempts = client.get(f"/tasks/{created['id']}/attempts").json()
    assert attempts[0]["outcome"] == "ok"
    assert attempts[0]["duration_ms"] is not None


def test_a_task_can_be_deleted(client):
    created = client.post("/tasks", json=_daily()).json()
    assert client.delete(f"/tasks/{created['id']}").json() == {"deleted": True}
    assert client.get(f"/tasks/{created['id']}").status_code == 404


def test_an_unknown_task_is_404(client):
    assert client.get("/tasks/4242").status_code == 404
    assert client.get("/tasks/4242").json()["error"] == "TaskNotFoundError"


def test_a_stopped_kai_refuses_to_run_a_task_on_demand(client):
    """A halt that one entry point can walk around is not a halt.

    `run now` arrives straight from this route, so the scheduler cannot rely on
    its own tick having checked first.
    """
    created = client.post("/tasks", json=_daily()).json()
    was_due = created["next_due"]
    client.post("/governance/stop", json={"reason": "halt"})

    after = client.post(f"/tasks/{created['id']}/run").json()
    assert after["attempts"][0]["outcome"] == "refused"
    assert "halt" in after["attempts"][0]["detail"]
    assert after["next_due"] == was_due, "a refusal must not consume the occurrence"


def test_work_resumes_after_the_stop_is_released(client):
    created = client.post("/tasks", json=_daily()).json()
    client.post("/governance/stop", json={"reason": "halt"})
    client.post(f"/tasks/{created['id']}/run")
    client.post("/governance/resume")

    after = client.post(f"/tasks/{created['id']}/run").json()
    assert after["last_outcome"] == "ok"


def test_tasks_are_listed_soonest_first(client):
    client.post("/tasks", json=_daily(name="nightly"))
    client.post(
        "/tasks",
        json={"name": "soon", "action": "noop", "trigger": "every", "every_minutes": 5},
    )
    assert [t["name"] for t in client.get("/tasks").json()][0] == "soon"


def test_the_self_check_is_scheduled_without_being_asked_for(client):
    """Both halves existed since Modules 17 and 20 and were never introduced,
    which is how the model server stayed down for a day."""
    names = {t["name"] for t in client.get("/tasks").json()}
    assert "self-check" in names


def _self_check(client) -> dict:
    """Found by name. The route keys on id; the seeding keys on name."""
    return next(t for t in client.get("/tasks").json() if t["name"] == "self-check")


def test_the_self_check_does_not_run_during_startup(client):
    """A health check that runs while the backend is still starting measures a
    system that is not up yet, and records FAIL on every boot - the habit that
    teaches people to ignore red."""
    task = _self_check(client)
    assert task["attempts"] == []
    assert task["next_due"] is not None


def test_the_self_check_can_be_disabled_and_stays_disabled(client):
    """Configuration decides the interval a task starts with. From then on the
    task is the user's - a setting that silently re-enables something somebody
    turned off is a setting nobody can trust."""
    from kai.backend.scheduler import ensure_self_check

    task = _self_check(client)
    assert client.post(f"/tasks/{task['id']}/disable").json()["state"] == "disabled"

    ensure_self_check(client.app.state.tasks, 30)
    assert _self_check(client)["state"] == "disabled"


def test_the_scheduler_can_be_told_not_to_run_anything(config, tasks):
    """A second backend serving the API must not race the first to run the same
    task - and a test process should not share itself with a worker firing
    whatever happens to be due."""
    from dataclasses import replace

    from kai.brain.adapters import EchoAdapter

    app = create_app(
        config=replace(config, tasks=replace(config.tasks, enabled=True)),
        brain=Brain(EchoAdapter(model="echo"), system_prompt="x"),
        tasks=tasks,
    )
    with TestClient(app) as client:
        assert client.get("/tasks").status_code == 200, "the API still works"
    assert app.state.scheduler._thread is None, "and it was shut down cleanly"


def test_the_first_self_check_waits_a_minute_not_an_interval(client):
    """It once deferred by the whole interval, on the strength of a "~50 s to
    load a cold model" figure that turned out to be ~7 s. Waiting half an hour
    for the first health signal was buying safety at a price that was never
    real."""
    from datetime import UTC, datetime

    from kai.backend.scheduler import FIRST_RUN_DELAY_SECONDS

    task = _self_check(client)
    due = datetime.fromisoformat(task["next_due"])
    seconds = (due - datetime.now(UTC)).total_seconds()
    assert 0 < seconds <= FIRST_RUN_DELAY_SECONDS + 5
