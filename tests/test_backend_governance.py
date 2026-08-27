"""Governance endpoints."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.governance import Governor, Limits
from kai.tools import build_manager


@pytest.fixture
def governor():
    built = Governor.in_memory(
        limits=Limits(timeout_seconds=0.25, per_minute=4, per_minute_per_tool=2)
    )
    yield built
    built.close()


@pytest.fixture
def client(
    config, adapter, memory, personality, planner, speech, diary, governor, tmp_path
):
    tools = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        governor=governor,
    )
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        governor=governor,
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_the_limits_are_visible(client):
    body = client.get("/governance").json()
    assert body["timeout_seconds"] == 0.25
    assert body["per_minute"] == 4
    assert body["stop"]["active"] is False


def test_stopping_and_resuming(client):
    stopped = client.post("/governance/stop", json={"reason": "testing"}).json()
    assert stopped["active"] is True
    assert stopped["reason"] == "testing"
    assert client.get("/governance").json()["stop"]["active"] is True

    resumed = client.post("/governance/resume").json()
    assert resumed["active"] is False


def test_a_stop_makes_tools_return_503(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    client.post("/governance/stop", json={"reason": "halt"})

    response = client.post(
        "/tools/execute",
        json={"tool": "read_file", "arguments": {"path": str(tmp_path / "a.txt")}},
    )
    assert response.status_code == 503
    assert response.json()["error"] == "EmergencyStopError"
    assert "halt" in response.json()["detail"]
    assert "/governance/resume" in response.json()["hint"]


def test_work_flows_again_after_resume(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    body = {"tool": "read_file", "arguments": {"path": str(tmp_path / "a.txt")}}
    client.post("/governance/stop", json={"reason": "halt"})
    client.post("/governance/resume")
    assert client.post("/tools/execute", json=body).status_code == 200


def test_the_rate_limit_returns_429(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    body = {"tool": "read_file", "arguments": {"path": str(tmp_path / "a.txt")}}
    assert client.post("/tools/execute", json=body).status_code == 200
    assert client.post("/tools/execute", json=body).status_code == 200

    limited = client.post("/tools/execute", json=body)
    assert limited.status_code == 429
    assert limited.json()["error"] == "RateLimitError"


def test_the_audit_log_shows_what_happened(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    client.post(
        "/tools/execute",
        json={"tool": "read_file", "arguments": {"path": str(tmp_path / "a.txt")}},
    )
    events = client.get("/governance/audit").json()
    assert events[0]["tool"] == "read_file"
    assert events[0]["outcome"] == "allowed"
    assert events[0]["ok"] is True
    assert events[0]["duration_ms"] is not None


def test_the_audit_log_shows_what_was_refused(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    client.post("/governance/stop", json={"reason": "halt"})
    client.post(
        "/tools/execute",
        json={"tool": "read_file", "arguments": {"path": str(tmp_path / "a.txt")}},
    )
    refused = client.get("/governance/audit", params={"outcome": "refused"}).json()
    assert refused[0]["tool"] == "read_file"
    assert "stopped" in refused[0]["reason"]


def test_the_audit_log_can_be_filtered_by_tool(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    client.post(
        "/tools/execute",
        json={"tool": "read_file", "arguments": {"path": str(tmp_path / "a.txt")}},
    )
    client.post("/tools/execute", json={"tool": "system_status"})
    only = client.get("/governance/audit", params={"tool": "system_status"}).json()
    assert [e["tool"] for e in only] == ["system_status"]


def test_the_audit_log_is_read_only_over_http(client):
    """No route writes to it. The record is a by-product of acting."""
    assert client.delete("/governance/audit").status_code in (404, 405)
    assert client.post("/governance/audit").status_code in (404, 405)


def test_current_load_is_reported(client, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    assert client.get("/governance").json()["calls_last_minute"] == 0
    client.post(
        "/tools/execute",
        json={"tool": "read_file", "arguments": {"path": str(tmp_path / "a.txt")}},
    )
    assert client.get("/governance").json()["calls_last_minute"] == 1


def test_status_shows_whether_kai_is_stopped(client):
    """The one place people already look."""
    assert client.get("/status").json()["stopped"] is False
    client.post("/governance/stop", json={"reason": "halt"})
    assert client.get("/status").json()["stopped"] is True
