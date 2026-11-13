"""Local Phase 18 console and explicit Deep Think policy checks."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from kai.backend.auth import COOKIE_POSTS
from kai.backend.camera_monitor import CameraMonitor
from kai.backend.console_page import SCRIPT, STYLE, _overview
from kai.backend.routes import deep_think
from kai.backend.routes.deep_think import DeepThinkRequest
from kai.config import CameraConfig, NodesConfig, VisionConfig, load_config
from kai.errors import ConfigError
from kai.memory import Memory
from kai.vision import Vision


def _config(*, enabled: bool):
    values = {"KAI_BRAIN_PROVIDER": "echo"}
    if enabled:
        values.update(
            {
                "KAI_NODES": "gaming-pc[vision-deep]=ollama@http://pc:11434",
                "KAI_VISION_BASE_URL": "http://pc:11434",
                "KAI_CAMERA_WORKLOAD_URL": "http://pc:8766/workload",
                "KAI_DEEP_THINK_ENABLED": "true",
                "KAI_DEEP_THINK_MODEL": "qwen3.5:9b",
                "KAI_DEEP_THINK_BASE_URL": "http://pc:11434",
            }
        )
    return load_config(environ=values)


class Monitor:
    def __init__(self, busy=False, *, endpoint=True, vision_idle=True):
        self.busy = busy
        self.endpoint = endpoint
        self.vision_idle = vision_idle
        self.reserved = False

    def workload_snapshot(self):
        return {"busy": self.busy, "gpu_eligible": self.busy is False}

    def reasoning_available(self):
        return self.vision_idle

    def _request_json(self, url):
        if not self.endpoint:
            raise TimeoutError("model endpoint timed out")
        return {"models": [{"name": "qwen3.5:9b"}]}

    def reserve_reasoning(self):
        self.reserved = True
        return True

    def release_reasoning(self):
        self.reserved = False


def test_status_readiness_requires_idle_reachable_completion_model():
    config = _config(enabled=True)
    assert deep_think._readiness(config, Monitor())[0] is True
    assert deep_think._readiness(config, Monitor(busy=True))[0] is False
    assert deep_think._readiness(config, Monitor(endpoint=False))[0] is False

    class NoCompletionModel(Monitor):
        def _request_json(self, url):
            return {"models": [{"name": "qwen2.5vl:7b"}]}

    ready, reason = deep_think._readiness(config, NoCompletionModel())
    assert ready is False
    assert "not installed" in reason


@pytest.mark.parametrize("busy", [True, None])
def test_busy_or_unknown_workload_falls_back_without_remote(monkeypatch, busy):
    memory = Memory.in_memory()
    conversation = memory.start_conversation()
    monkeypatch.setattr(
        deep_think, "_remote_answer", lambda *args: pytest.fail("remote used")
    )
    monkeypatch.setattr(
        deep_think, "_venus_answer", lambda *args: ("Venus answer", "local")
    )
    result = deep_think._run(
        DeepThinkRequest(prompt="Solve this", conversation_id=conversation.id),
        _config(enabled=True),
        Monitor(busy),
        memory,
    )
    assert result.node == "venus" and result.notice
    assert [t.content for t in memory.history(conversation.id)] == [
        "Solve this",
        "Venus answer",
    ]
    memory.close()


def test_offline_model_endpoint_and_disabled_setting_fall_back(monkeypatch):
    monkeypatch.setattr(
        deep_think, "_remote_answer", lambda *args: pytest.fail("remote used")
    )
    monkeypatch.setattr(
        deep_think, "_venus_answer", lambda *args: ("local", "venus-model")
    )
    for config, monitor in [
        (_config(enabled=True), Monitor(endpoint=False)),
        (_config(enabled=False), Monitor()),
    ]:
        memory = Memory.in_memory()
        result = deep_think._run(
            DeepThinkRequest(prompt="Think"), config, monitor, memory
        )
        assert result.node == "venus" and result.notice
        memory.close()


def test_remote_failure_and_workload_change_fall_back(monkeypatch):
    def remote_failure(*args):
        raise TimeoutError("remote failed")

    class ChangingMonitor(Monitor):
        def __init__(self):
            super().__init__()
            self.reads = 0

        def workload_snapshot(self):
            self.reads += 1
            return {"busy": self.reads > 1, "gpu_eligible": self.reads == 1}

    monkeypatch.setattr(deep_think, "_remote_answer", remote_failure)
    monkeypatch.setattr(
        deep_think, "_venus_answer", lambda *args: ("local", "venus-model")
    )
    for monitor in (Monitor(), ChangingMonitor()):
        memory = Memory.in_memory()
        result = deep_think._run(
            DeepThinkRequest(prompt="Think"), _config(enabled=True), monitor, memory
        )
        assert result.node == "venus" and result.notice
        assert monitor.reserved is False
        if isinstance(monitor, ChangingMonitor):
            assert monitor.reads == 2
        memory.close()


def test_deep_think_requires_explicit_scoped_role_and_workload():
    with pytest.raises(ConfigError, match="vision-deep"):
        load_config(
            environ={
                "KAI_BRAIN_PROVIDER": "echo",
                "KAI_DEEP_THINK_ENABLED": "true",
                "KAI_DEEP_THINK_MODEL": "qwen3.5:9b",
                "KAI_DEEP_THINK_BASE_URL": "http://pc:11434",
                "KAI_VISION_BASE_URL": "http://pc:11434",
                "KAI_CAMERA_WORKLOAD_URL": "http://pc:8766/workload",
                "KAI_NODES": "gaming-pc[vision-only]=ollama@http://pc:11434",
            }
        )


def test_explicit_remote_turn_sends_only_bounded_context_and_records_result(
    monkeypatch,
):
    memory = Memory.in_memory()
    memory.store("unrelated private memory")
    conversation = memory.start_conversation()
    monitor = Monitor()
    seen = []
    monkeypatch.setattr(
        deep_think,
        "_remote_answer",
        lambda config, prompt: (seen.append(prompt) or "Reasoned answer", "qwen3.5:9b"),
    )
    result = deep_think._run(
        DeepThinkRequest(
            prompt="Plan the task",
            context="Only this note",
            conversation_id=conversation.id,
            device_id="venus",
        ),
        _config(enabled=True),
        monitor,
        memory,
    )
    assert result.node == "gaming-pc" and result.model == "qwen3.5:9b"
    assert "Only this note" in seen[0]
    assert "unrelated private memory" not in seen[0]
    assert [t.content for t in memory.history(conversation.id)] == [
        "Plan the task",
        "Reasoned answer",
    ]
    assert monitor.reserved is False
    memory.close()


def test_vision_lease_excludes_reasoning_and_releases():
    monitor = CameraMonitor(
        CameraConfig(), VisionConfig(), NodesConfig(), camera=object(), vision=Vision()
    )
    with monitor.vision_lease():
        assert monitor.reserve_reasoning() is False
    assert monitor.reserve_reasoning() is True
    with (
        pytest.raises(Exception, match="reserved for Deep Think"),
        monitor.vision_lease(),
    ):
        pass
    monitor.release_reasoning()
    assert monitor.reasoning_available()


def test_console_structure_privacy_and_approval_boundary(client):
    page = client.get("/console").text
    for anchor in (
        'id="overview"',
        'id="systems"',
        'id="activity"',
        'id="approvals"',
        'id="system-cards"',
        'id="alerts"',
    ):
        assert anchor in page
    assert "max-width: 700px" in STYLE
    assert "min-height: 48px" in STYLE
    assert "Approval credentials" in page
    assert 'id="show-noticed"' not in page
    assert 'id="show-candidates"' not in page
    assert "/chat/deep-think" in COOKIE_POSTS
    assert "/runs/1/approve" not in COOKIE_POSTS
    assert (
        "answer.dataset.device = `${result.node} · ${result.model}`"
        in client.get("/").text
    )


def test_disabled_deep_think_route_answers_on_venus(client, memory):
    conversation = memory.start_conversation()
    response = client.post(
        "/chat/deep-think",
        json={
            "prompt": "Plan the task",
            "conversation_id": conversation.id,
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["node"] == "venus" and result["notice"]
    assert result["conversation_id"] == conversation.id
    assert [turn.content for turn in memory.history(conversation.id)][
        0
    ] == "Plan the task"


def test_console_health_never_calls_unreadable_or_stale_checks_healthy():
    now = datetime.now(UTC)
    check = SimpleNamespace(name="backup", verdict="pass", at=now)
    dash = SimpleNamespace(
        stopped=False,
        checks_unreadable=True,
        checks=[check],
        checks_stale_after_minutes=10,
    )
    assert _overview(dash)[0] == "Checks unavailable"
    dash.checks_unreadable = False
    dash.checks = [
        SimpleNamespace(name="backup", verdict="pass", at=now - timedelta(hours=1))
    ]
    assert _overview(dash)[0] == "Checks stale"
    dash.checks = [check, SimpleNamespace(name="gpu", verdict="skipped", at=now)]
    assert _overview(dash)[0] == "Checks incomplete"


def test_console_script_parses():
    if not shutil.which("node"):
        pytest.skip("Node unavailable")
    checked = subprocess.run(
        ["node", "--check", "-"],
        input=SCRIPT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=10,
    )
    assert checked.returncode == 0, checked.stderr


def test_console_pc_card_does_not_turn_missing_or_old_workload_green():
    if not shutil.which("node"):
        pytest.skip("Node unavailable")
    function = (
        "function observedTime"
        + SCRIPT.split("function observedTime", 1)[1].split(
            "function showTelemetry", 1
        )[0]
    )
    script = f"""
    function el(tag, cls, text) {{ return {{tag, className: cls || '',
      textContent: text || '', children: [],
      append(...xs) {{ this.children.push(...xs); }} }}; }}
    function short(model) {{ return String(model).split('/').pop(); }}
    function gib(mib) {{ return (mib / 1024).toFixed(1); }}
    let lastCompute = null;
    {function}
    const node = {{known: true, name: 'gaming-pc', models: [], link: 'direct cable'}};
    const at = '2026-10-12T12:00:00Z';
    const cases = [
      systemCard('Gaming PC', node, {{state:'unavailable'}}, at, true, null),
      systemCard('Gaming PC', node, {{state:'idle'}}, at, false, at),
      systemCard('Gaming PC', node, {{state:'unknown'}}, at, true, at),
      systemCard('Gaming PC', node, {{state:'idle'}}, at, true, at),
    ];
    console.log(JSON.stringify(cases.map(card => card.children[1].textContent)));
    """
    checked = subprocess.run(
        ["node", "-e", script], text=True, capture_output=True, timeout=10
    )
    assert checked.returncode == 0, checked.stderr
    assert json.loads(checked.stdout) == [
        "unavailable",
        "stale",
        "unknown",
        "available",
    ]
