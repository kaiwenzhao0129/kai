"""Vision endpoints."""

from __future__ import annotations

import base64
import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.camera_monitor import CameraMonitor
from kai.brain import Brain
from kai.config import CameraConfig, NodesConfig, NodeSpec, VisionConfig
from kai.errors import CameraUnavailableError, VisionError, VisionUnavailableError
from kai.vision import Vision

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmM"
    "IQAAAABJRU5ErkJggg=="
)


class ChatCameraGate:
    def __init__(self, blocked=False):
        self.blocked = blocked
        self.leased = False

    def require_available(self):
        if self.blocked:
            raise VisionUnavailableError("Gaming PC busy")

    @contextmanager
    def vision_lease(self):
        self.leased = True
        try:
            yield
        finally:
            self.leased = False

    def snapshot(self):
        return {"state": "disabled", "enabled": False}

    def start(self):
        pass


@pytest.mark.parametrize(
    "look_once,blocked,captures", [(True, False, 1), (True, True, 0), (False, False, 0)]
)
def test_stream_camera_requires_explicit_request_and_open_gate(
    build, look_once, blocked, captures
):
    gate = ChatCameraGate(blocked)

    class Camera:
        calls = 0

        def capture(self):
            assert gate.leased
            self.calls += 1
            return PNG

    camera = Camera()
    with build(_seeing(), camera=camera, camera_monitor=gate) as client:
        response = client.post(
            "/chat/stream",
            json={
                "prompt": "Describe the scene",
                "look_once": look_once,
                "recall": False,
            },
        )
    assert camera.calls == captures
    assert not gate.leased
    assert base64.b64encode(PNG).decode() not in response.text
    if blocked:
        assert "event: error" in response.text
        assert "Gaming PC busy" in response.text
    else:
        done = next(
            json.loads(block.split("data: ")[1])
            for block in response.text.split("\n\n")
            if block.startswith("event: done")
        )
        assert bool(done["saw"]) == look_once
        if look_once:
            assert done["saw"]["source"] == "camera-chat"
            assert done["saw"]["model"] == "fake-vlm"


@pytest.mark.parametrize(
    "enabled,paused,age,expected",
    [
        (True, False, 2, True),
        (False, False, 2, False),
        (True, True, 2, False),
        (True, False, 10000, False),
        (True, False, -10, False),
    ],
)
def test_recent_camera_context_obeys_consent_and_freshness(
    enabled, paused, age, expected
):
    monitor = CameraMonitor(
        CameraConfig(), VisionConfig(), NodesConfig(), None, Vision()
    )
    monitor._enabled = enabled
    monitor._paused = paused
    monitor._snapshot.update(
        state="ready",
        last_seen=(datetime.now(UTC) - timedelta(seconds=age)).isoformat(),
        last_description={"text": "a desk"},
    )
    assert bool(monitor.recent_observation()) == expected


def test_camera_lease_rejects_overlap():
    monitor = CameraMonitor(
        CameraConfig(), VisionConfig(), NodesConfig(), None, Vision()
    )
    with (
        monitor.vision_lease(),
        pytest.raises(VisionUnavailableError, match="already active"),
        monitor.vision_lease(),
    ):
        pass
    assert monitor._manual_vision_count == 0


@pytest.fixture
def build(config, adapter, memory, personality, planner, speech, diary, tmp_path):
    class CameraGate:
        def require_available(self):
            return None

        def snapshot(self):
            return {"state": "ready", "last_description": None}

        def start(self):
            return None

    def make(vision, camera=None, camera_monitor=None):
        app = create_app(
            config=replace(
                config,
                tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
            ),
            brain=Brain(adapter, system_prompt="SYS"),
            memory=memory,
            personality=personality,
            planner=planner,
            speech=speech,
            diary=diary,
            vision=vision,
            camera=camera,
            camera_monitor=camera_monitor or CameraGate(),
        )
        return TestClient(app, raise_server_exceptions=False)

    return make


def _seeing(answer="a small red square"):
    return Vision(describer=lambda data, fmt, prompt: answer, model="fake-vlm")


def test_a_blind_kai_says_so_rather_than_failing(build):
    """The ordinary state, not a fault."""
    with build(Vision()) as client:
        body = client.get("/vision").json()
    assert body == {"available": False, "model": ""}


def test_describing_without_a_model_is_501(build):
    with build(Vision()) as client:
        response = client.post(
            "/vision/describe",
            json={"image": base64.b64encode(PNG).decode()},
        )
    assert response.status_code == 501
    assert "KAI_VISION_MODEL" in response.json()["hint"]


def test_an_uploaded_image_is_described(build):
    with build(_seeing()) as client:
        body = client.post(
            "/vision/describe",
            json={"image": base64.b64encode(PNG).decode(), "source": "a screenshot"},
        ).json()
    assert body["text"] == "a small red square"
    assert body["model"] == "fake-vlm"
    assert body["source"] == "a screenshot"
    assert len(body["digest"]) == 16


def test_the_response_does_not_carry_the_image_back(build):
    """Nothing keeps it, including the reply."""
    encoded = base64.b64encode(PNG).decode()
    with build(_seeing()) as client:
        response = client.post("/vision/describe", json={"image": encoded})
    assert encoded not in response.text


def test_an_asleep_vision_machine_is_a_503_not_a_422(build):
    """Unreachable and unprocessable are different answers.

    Since 2026-09-14 the vision model runs on a second machine
    (`docs/vision.md`), and that machine sleeps. Reporting its absence as 422
    tells the caller their *image* was the problem and sends them to debug a
    PNG, when the truth is that a computer in the next room is off. 503 with a
    named reason is what Module 30 does everywhere else.
    """

    def unreachable(data, fmt, prompt):
        raise VisionUnavailableError("cannot reach http://192.168.0.136:11434")

    vision = Vision(describer=unreachable, model="qwen2.5vl:7b")
    with build(vision) as client:
        response = client.post(
            "/vision/describe", json={"image": base64.b64encode(PNG).decode()}
        )

    assert response.status_code == 503
    assert "cannot reach" in response.json()["detail"]
    # The hint is the part a person acts on.
    assert "asleep" in response.json()["hint"]


def test_a_picture_kai_cannot_parse_is_still_a_422(build):
    """The distinction only works if the other half keeps its old answer."""

    def refused(data, fmt, prompt):
        raise VisionError("the vision backend refused: unsupported format")

    with build(Vision(describer=refused, model="qwen2.5vl:7b")) as client:
        response = client.post(
            "/vision/describe", json={"image": base64.b64encode(PNG).decode()}
        )
    assert response.status_code == 422


def test_camera_captures_one_frame_only_when_explicitly_requested(build):
    class Camera:
        def __init__(self):
            self.calls = 0

        def capture(self):
            self.calls += 1
            return PNG

    seen = []
    camera = Camera()
    vision = Vision(
        describer=lambda data, fmt, prompt: seen.append((data, fmt, prompt)) or "clear",
        model="fake-vlm",
    )
    with build(vision, camera) as client:
        response = client.post(
            "/vision/camera",
            json={"detail": "brief", "prompt": "Is anyone in view?"},
        )

    assert response.status_code == 200
    assert response.json()["text"] == "clear"
    assert response.json()["source"] == "camera"
    assert "Is anyone in view?" in seen[0][2]
    assert camera.calls == 1
    assert base64.b64encode(PNG).decode() not in response.text


def test_camera_is_not_opened_without_a_vision_model(build):
    class Camera:
        calls = 0

        def capture(self):
            self.calls += 1
            return PNG

    camera = Camera()
    with build(Vision(), camera) as client:
        response = client.post("/vision/camera", json={})

    assert response.status_code == 501
    assert camera.calls == 0


def test_camera_is_not_opened_when_the_pc_workload_gate_is_closed(build):
    class Camera:
        calls = 0

        def capture(self):
            self.calls += 1
            return PNG

    class BusyGate:
        def require_available(self):
            raise VisionUnavailableError("camera paused for Photoshop")

        def snapshot(self):
            return {"state": "paused"}

        def start(self):
            return None

    camera = Camera()
    with build(_seeing(), camera, BusyGate()) as client:
        response = client.post("/vision/camera", json={})

    assert response.status_code == 503
    assert response.json()["detail"] == "camera paused for Photoshop"
    assert camera.calls == 0


def test_camera_gate_refuses_a_vision_target_other_than_gaming_pc():
    monitor = CameraMonitor(
        CameraConfig(workload_url="http://127.0.0.1:1/status"),
        VisionConfig(model="qwen2.5vl:7b", base_url="http://127.0.0.1:11434"),
        NodesConfig(
            remote=(NodeSpec("local-copy", "ollama", "http://127.0.0.1:11434"),)
        ),
        camera=object(),
        vision=_seeing(),
    )

    allowed, reason = monitor.availability()

    assert not allowed
    assert "restricted to the gaming-pc" in reason


def test_camera_capture_failure_is_a_503(build):
    class Camera:
        def capture(self):
            raise CameraUnavailableError("no frame")

    with build(_seeing(), Camera()) as client:
        response = client.post("/vision/camera", json={})

    assert response.status_code == 503
    assert response.json()["detail"] == "no frame"


def test_bad_base64_is_a_422(build):
    with build(_seeing()) as client:
        response = client.post("/vision/describe", json={"image": "not base64 !!"})
    assert response.status_code == 422


def test_something_that_is_not_an_image_is_refused(build):
    with build(_seeing()) as client:
        response = client.post(
            "/vision/describe",
            json={"image": base64.b64encode(b"#!/bin/sh").decode()},
        )
    assert response.status_code == 501
    assert "do not look like" in response.json()["detail"]


def test_a_path_inside_the_allowed_paths_is_described(build, tmp_path):
    image = tmp_path / "shot.png"
    image.write_bytes(PNG)
    with build(_seeing()) as client:
        body = client.post("/vision/describe-path", json={"path": str(image)}).json()
    assert body["text"] == "a small red square"
    assert body["source"] == str(image)


def test_a_path_outside_them_is_refused(build, tmp_path):
    """The same list the file tools use. A second list would be a second thing
    to keep in step."""
    outside = tmp_path.parent / "elsewhere.png"
    outside.write_bytes(PNG)
    with build(_seeing()) as client:
        response = client.post("/vision/describe-path", json={"path": str(outside)})
    assert response.status_code == 422
    assert "outside the allowed paths" in response.json()["detail"]


def test_a_caller_can_ask_its_own_question(build):
    seen: list[str] = []
    vision = Vision(
        describer=lambda data, fmt, prompt: seen.append(prompt) or "the red one",
        model="fake-vlm",
    )
    with build(vision) as client:
        client.post(
            "/vision/describe",
            json={
                "image": base64.b64encode(PNG).decode(),
                "prompt": "which of these is the error?",
            },
        )
    assert seen == ["which of these is the error?"]


def test_the_detail_level_reaches_the_model(build):
    seen: list[str] = []
    vision = Vision(
        describer=lambda data, fmt, prompt: seen.append(prompt) or "x",
        model="fake-vlm",
    )
    with build(vision) as client:
        client.post(
            "/vision/describe",
            json={"image": base64.b64encode(PNG).decode(), "detail": "text"},
        )
    assert "verbatim" in seen[0]


def test_camera_shutdown_wakes_idle_wait_without_capture(monkeypatch):
    import threading
    from unittest.mock import Mock

    monitor = CameraMonitor(
        CameraConfig(), VisionConfig(), NodesConfig(), None, Vision()
    )
    waiting = threading.Event()
    original = monitor._idle.wait

    def wait(timeout):
        waiting.set()
        return original(timeout)

    observe = Mock()
    monkeypatch.setattr(monitor, "_observe_once", observe)
    monkeypatch.setattr(monitor._idle, "wait", wait)
    observer = threading.Thread(target=monitor._run, daemon=True)
    monitor._observer_thread = observer
    observer.start()
    try:
        assert waiting.wait(2)
    finally:
        monitor.close()
    assert not observer.is_alive()
    assert not monitor._idle.is_set()
    observe.assert_not_called()
