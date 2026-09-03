"""Observability endpoints, including the dashboard."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.governance import Governor
from kai.observability import Recorder
from kai.tools import build_manager


@pytest.fixture
def recorder():
    built = Recorder.in_memory(node="venus")
    yield built
    built.close()


@pytest.fixture
def governor():
    built = Governor.in_memory()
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
    recorder,
    governor,
    tmp_path,
):
    tools = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        governor=governor,
    )
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS", observer=recorder.observe),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        governor=governor,
        recorder=recorder,
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_a_chat_turn_is_recorded_as_a_generation(client):
    client.post("/chat", json={"prompt": "hello there"})
    body = client.get("/observability/generations").json()
    assert body
    assert body[0]["node"] == "venus"
    assert body[0]["ok"] is True


def test_a_run_can_be_asked_for_by_its_trace(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    run = client.post("/runs", json={"goal": "look at the directory"}).json()
    assert run["trace"], "the run reports its own trace"

    story = client.get(f"/observability/traces/{run['trace']}").json()
    assert story["trace"] == run["trace"]
    assert story["generations"], "the plan draft and every step"


def test_an_unknown_trace_is_empty_rather_than_an_error(client):
    """Asking about something that never happened is a valid question."""
    body = client.get("/observability/traces/run:nope").json()
    assert body["generations"] == []
    assert body["tools"] == []


def test_the_dashboard_assembles_the_present_tense(client):
    body = client.get("/observability").json()
    for key in (
        "stopped",
        "environment",
        "memories",
        "runs_active",
        "runs_awaiting_approval",
        "calls_last_minute",
        "models",
        "nodes",
        "checks",
    ):
        assert key in body, key
    assert body["stopped"] is False
    assert body["tools_enabled"] is True


def test_the_dashboard_shows_a_stop(client):
    client.post("/governance/stop", json={"reason": "halt"})
    body = client.get("/observability").json()
    assert body["stopped"] is True
    assert body["stop_reason"] == "halt"


def test_the_dashboard_counts_runs_waiting_on_a_person(client, tmp_path):
    assert client.get("/observability").json()["runs_awaiting_approval"] == 0


def test_the_dashboard_reports_model_usage(client):
    client.post("/chat", json={"prompt": "hello there"})
    models = client.get("/observability").json()["models"]
    assert models
    assert models[0]["calls"] >= 1


def test_checks_can_be_run_on_demand(client):
    results = client.post("/observability/checks/run").json()
    names = {r["name"] for r in results}
    assert "writes-need-confirmation" in names
    assert all(r["verdict"] in ("pass", "fail", "skipped") for r in results)


def test_one_check_can_be_run_alone(client):
    results = client.post(
        "/observability/checks/run", params={"name": "tools-reachable"}
    ).json()
    assert [r["name"] for r in results] == ["tools-reachable"]
    assert results[0]["verdict"] == "pass"


def test_check_results_are_kept(client):
    client.post("/observability/checks/run", params={"name": "tools-reachable"})
    history = client.get(
        "/observability/checks", params={"name": "tools-reachable"}
    ).json()
    assert len(history) >= 1
    assert history[0]["expected"]


def test_the_dashboard_shows_the_latest_check_result(client):
    assert client.get("/observability").json()["checks"] == []
    client.post("/observability/checks/run", params={"name": "tools-reachable"})
    checks = client.get("/observability").json()["checks"]
    assert [c["name"] for c in checks] == ["tools-reachable"]


def test_the_confirmation_invariant_is_checked_over_http(client):
    """If this ever reports pass by not running, that is worse than failing."""
    result = client.post(
        "/observability/checks/run", params={"name": "writes-need-confirmation"}
    ).json()[0]
    assert result["verdict"] == "pass"
    assert "confirmation" in result["observed"].lower()


# -- token usage on the dashboard --------------------------------------------


def test_the_dashboard_reports_tokens_per_model(client, adapter) -> None:
    """ "How much has this cost me" is a question the store could always answer
    and the dashboard could not."""
    adapter.prompt_tokens = 400
    client.post("/chat", json={"prompt": "hello"})

    usage = client.get("/observability").json()["models"]
    assert usage, "a completion should appear in the window"
    row = usage[0]
    assert row["tokens"] == 7, "the fake adapter reports 7 generated"
    assert row["prompt_tokens"] == 400


def test_token_totals_add_up_across_calls(client, adapter) -> None:
    adapter.prompt_tokens = 100
    for _ in range(3):
        client.post("/chat", json={"prompt": "hello"})

    row = client.get("/observability").json()["models"][0]
    assert row["calls"] == 3
    assert row["tokens"] == 21
    assert row["prompt_tokens"] == 300


def test_a_backend_that_counts_nothing_reports_zero(client, adapter) -> None:
    """Both token columns are nullable, and SUM over nothing but NULLs is NULL.
    A dashboard answering "how much" with `null` is worse than one saying 0."""
    adapter.prompt_tokens = None
    client.post("/chat", json={"prompt": "hello"})

    row = client.get("/observability").json()["models"][0]
    assert row["prompt_tokens"] == 0
    assert row["tokens"] == 7
