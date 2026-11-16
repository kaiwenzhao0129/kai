"""Local policy boundary checks; no PC service or model is started."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from kai.backend.auth import COOKIE_POSTS
from kai.backend.camera_monitor import CameraMonitor
from kai.backend.console_page import SCRIPT
from kai.config import CameraConfig, NodesConfig, VisionConfig
from kai.tools.builtin import infra
from kai.tools.builtin.infra import GamingPcStatus
from kai.vision import Vision


def monitor(control_path=None):
    return CameraMonitor(
        CameraConfig(workload_url="mock://workload"),
        VisionConfig(),
        NodesConfig(),
        camera=object(),
        vision=Vision(),
        control_path=control_path,
    )


def sample(*, age=0, eligible=True, external=4.0):
    return {
        "busy": not eligible,
        "gpu_eligible": eligible,
        "gpu_name": "RX test adapter",
        "gpu_utilization_percent": 55.0,
        "external_gpu_utilization_percent": external,
        "gpu_attribution": "excludes_kai_model_processes",
        "sampled_at": (datetime.now(UTC) - timedelta(seconds=age)).isoformat(),
        "age_seconds": age,
        "reason": "settled" if eligible else "busy",
    }


def test_fresh_external_use_and_tool_answer():
    subject = monitor()
    subject._request_json = lambda *a, **k: sample()
    status = subject.workload_snapshot()
    assert status["state"] == "idle" and status["gpu_eligible"] is True
    assert status["external_gpu_utilization_percent"] == 4.0
    assert status["gpu_utilization_percent"] == 55.0
    assert status["gpu_state"] == "fresh"
    assert status["external_gpu_state"] == "fresh"
    assert status["vram_state"] == "unsupported"

    def compute():
        return {
            "nodes": [
                {
                    "name": "gaming-pc",
                    "known": True,
                    "link": "direct cable",
                    "models": [],
                }
            ]
        }

    answer = GamingPcStatus(subject.workload_snapshot, compute).run({}).output
    assert "excluding Kai" in answer and "4.0%" in answer
    assert "including Kai: 55.0%" in answer
    assert "direct cable" in answer and "resident models: none" in answer


def test_stale_missing_attribution_and_old_monitor_fail_closed():
    subject = monitor()
    for payload in (
        sample(age=30),
        {**sample(), "gpu_eligible": None},
        {**sample(), "sampled_at": None},
        {**sample(), "gpu_attribution": "unavailable"},
    ):
        subject._request_json = lambda *a, value=payload, **k: value
        status = subject.workload_snapshot()
        assert status["gpu_eligible"] is False
        assert status["state"] in {"stale", "unknown"}
        if payload.get("sampled_at") is None:
            assert status["gpu_state"] == "unavailable"
        if payload.get("sampled_at") and status["state"] == "stale":
            assert status["gpu_state"] == "stale"
        if payload.get("gpu_attribution") == "unavailable":
            assert status["external_gpu_utilization_percent"] is None
            assert status["external_gpu_state"] == "unavailable"
    subject._request_json = lambda *a, **k: sample(age=30)
    answer = GamingPcStatus(subject.workload_snapshot).run({}).output
    assert "cannot give a current percentage" in answer
    assert "55.0" not in answer


def test_workload_freshness_uses_remote_age_across_host_clock_skew():
    subject = monitor()
    # The Gaming PC's own clock says the sample is fresh, while the Venus
    # clock puts its wall timestamp outside the 12-second window.
    subject._request_json = lambda *a, **k: sample(age=15) | {"age_seconds": 7.6}
    status = subject.workload_snapshot()
    assert status["state"] == "idle"
    assert status["gpu_eligible"] is True
    assert status["age_seconds"] == 7.6

    # A stale monitor sample must still fail closed even if its timestamp
    # appears recent to Venus.
    subject._request_json = lambda *a, **k: sample(age=0) | {"age_seconds": 15}
    status = subject.workload_snapshot()
    assert status["state"] == "stale"
    assert status["gpu_eligible"] is False
    assert status["external_gpu_utilization_percent"] is None

    # A malformed remote age is not allowed to fall back to a permissive
    # wall-clock comparison.
    subject._request_json = lambda *a, **k: sample(age=0) | {"age_seconds": None}
    status = subject.workload_snapshot()
    assert status["state"] == "unknown"
    assert status["gpu_eligible"] is False


def test_workload_probe_error_does_not_echo_url_or_exception_text():
    subject = monitor()

    def fail_probe(*args, **kwargs):
        raise OSError("https://user:secret@example.invalid/status")

    subject._request_json = fail_probe
    snapshot = subject.workload_snapshot()
    assert snapshot["state"] == "unavailable"
    assert "secret" not in snapshot["reason"]
    assert "example.invalid" not in snapshot["reason"]
    available, reason = subject.availability()
    assert available is False
    assert "secret" not in reason
    assert "example.invalid" not in reason


def test_manual_stop_blocks_new_work_without_process_termination():
    subject = monitor()
    subject._request_json = lambda *a, **k: sample()
    subject._unload_vision_model = lambda: None
    assert subject.workload_snapshot()["gpu_eligible"] is True
    subject.stop_pc_ai()
    assert subject.workload_snapshot()["state"] == "paused"
    assert subject.reserve_reasoning() is False
    subject.resume_pc_ai()
    assert subject.workload_snapshot()["gpu_eligible"] is True


def test_console_and_auth_boundary_keep_pc_states_separate():
    assert "/vision/workload/stop-ai" not in COOKIE_POSTS
    assert "/vision/workload/resume-ai" not in COOKIE_POSTS
    for label in ("Other GPU use", "Kai GPU access", "Models", "Link", "FPS"):
        assert label in SCRIPT
    assert "Stop AI on Gaming PC" in SCRIPT


def test_manual_stop_persists_in_existing_camera_control_file(tmp_path):
    path = tmp_path / "camera-monitor-control.json"
    subject = monitor(path)
    subject._unload_vision_model = lambda: None
    subject.stop_pc_ai()
    restored = monitor(path)
    assert restored.workload_snapshot()["state"] == "paused"
    restored.resume_pc_ai()
    assert monitor(path)._pc_ai_stopped() is False


def test_manual_stop_prevents_new_camera_capture():
    class Camera:
        def capture(self):
            raise AssertionError("camera must not capture after Stop AI")

    subject = monitor()
    subject.camera = Camera()
    subject._unload_vision_model = lambda: None
    subject.set_enabled(True)
    subject.stop_pc_ai()
    subject._observe_once()


def test_chat_tool_rechecks_age_after_model_probe(monkeypatch):
    ticks = iter((0.0, 13.0))
    monkeypatch.setattr(infra, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    answer = GamingPcStatus(
        lambda: {**sample(), "state": "idle", "age_seconds": 0.0},
        lambda: {"nodes": []},
    ).run({})
    assert "became stale" in answer.output
    assert "55.0" not in answer.output
