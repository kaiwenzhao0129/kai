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
