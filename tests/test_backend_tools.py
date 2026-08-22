"""Tool endpoints, especially the refusals."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain


def _client(config, adapter, memory, tools):
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt=""),
        memory=memory,
        tools=tools,
    )
    return TestClient(app, raise_server_exceptions=False)


def test_disabled_tools_return_501(client) -> None:
    """The default. Not an error - a deliberate switch."""
    response = client.post("/tools/execute", json={"tool": "system_status"})
    assert response.status_code == 501
    assert response.json()["error"] == "ToolsDisabledError"
    assert "docs/tools.md" in response.json()["hint"]


def test_listing_works_even_when_disabled(client) -> None:
    """Knowing what exists is not the same as being able to run it."""
    names = {tool["name"] for tool in client.get("/tools").json()}
    assert "system_status" in names


def test_status_reports_tools_disabled(client) -> None:
    assert client.get("/status").json()["tools_enabled"] is False


def test_listing_exposes_permissions(client) -> None:
    tools = {tool["name"]: tool["permission"] for tool in client.get("/tools").json()}
    assert tools["system_status"] == "read"
    assert tools["write_file"] == "write"


# -- enabled ------------------------------------------------------------------


@pytest.fixture
def armed(config, adapter, memory, enabled_tools):
    with _client(config, adapter, memory, enabled_tools) as client:
        yield client


def test_read_tool_runs_without_confirmation(armed) -> None:
    response = armed.post("/tools/execute", json={"tool": "system_status"})
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_write_tool_returns_409_with_a_token(armed, tmp_path) -> None:
    response = armed.post(
        "/tools/execute",
        json={
            "tool": "write_file",
            "arguments": {"path": str(tmp_path / "x.txt"), "content": "hello"},
        },
    )
    assert response.status_code == 409
    body = response.json()
    assert body["confirmation_token"]
    assert "write_file" in body["summary"]
    assert not (tmp_path / "x.txt").exists()


def test_confirmed_write_succeeds(armed, tmp_path) -> None:
    payload = {
        "tool": "write_file",
        "arguments": {"path": str(tmp_path / "x.txt"), "content": "hello"},
    }
    token = armed.post("/tools/execute", json=payload).json()["confirmation_token"]
    response = armed.post("/tools/execute", json={**payload, "confirmation": token})
    assert response.status_code == 200
    assert (tmp_path / "x.txt").read_text() == "hello"


def test_forged_token_is_403(armed, tmp_path) -> None:
    response = armed.post(
        "/tools/execute",
        json={
            "tool": "write_file",
            "arguments": {"path": str(tmp_path / "x.txt"), "content": "x"},
            "confirmation": "made-up",
        },
    )
    assert response.status_code == 403


def test_path_escape_is_422(armed) -> None:
    response = armed.post(
        "/tools/execute",
        json={"tool": "read_file", "arguments": {"path": "/etc/passwd"}},
    )
    assert response.status_code == 422
    assert "outside the allowed" in response.json()["detail"]


def test_unknown_tool_is_404(armed) -> None:
    response = armed.post("/tools/execute", json={"tool": "rm_rf"})
    assert response.status_code == 404


def test_status_reports_tools_enabled(armed) -> None:
    assert armed.get("/status").json()["tools_enabled"] is True
