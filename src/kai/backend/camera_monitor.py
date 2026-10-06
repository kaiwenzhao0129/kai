"""Fail-closed policy and optional live observations for the Venus camera.

Frames exist only while an individual inference is running. The latest text
result and availability state live in memory and disappear on restart.
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from typing import Any

from kai.config import CameraConfig, NodesConfig, VisionConfig
from kai.errors import VisionUnavailableError
from kai.logging import get_logger
from kai.vision import Detail, Vision

log = get_logger(__name__)


class CameraMonitor:
    """Gate every camera inference on the Gaming PC being idle and serving."""

    def __init__(
        self,
        config: CameraConfig,
        vision_config: VisionConfig,
        nodes_config: NodesConfig,
        camera: Any,
        vision: Vision,
    ) -> None:
        self.config = config
        self.vision_config = vision_config
        self.nodes_config = nodes_config
        self.camera = camera
        self.vision = vision
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._idle = threading.Event()
        self._guard_thread: threading.Thread | None = None
        self._observer_thread: threading.Thread | None = None
        self._snapshot: dict[str, Any] = {
            "state": "disabled",
            "reason": "live camera monitoring is disabled",
            "last_seen": None,
            "last_description": None,
        }

    def _request_json(self, url: str, timeout: float = 3.0) -> dict[str, Any]:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            value = json.loads(response.read().decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("expected a JSON object")
        return value

    def availability(self) -> tuple[bool, str]:
        """Unknown workload or unreachable Ollama always means do not capture."""
        if not self.config.workload_url:
            return False, "Gaming PC workload monitor is not configured"
        if not self.vision.available or not self.vision_config.base_url:
            return False, "Gaming PC vision model is not configured"
        pc = next(
            (node for node in self.nodes_config.remote if node.name == "gaming-pc"),
            None,
        )
        if pc is None or pc.base_url.rstrip("/") != self.vision_config.base_url.rstrip(
            "/"
        ):
            return False, "camera vision is restricted to the gaming-pc node"
        try:
            workload = self._request_json(self.config.workload_url)
        except (OSError, ValueError, urllib.error.URLError) as exc:
            return False, f"Gaming PC workload status is unavailable: {exc}"
        if workload.get("busy") is not False:
            app = str(workload.get("app") or "unknown workload")
            reason = str(workload.get("reason") or "workload status is not idle")
            return False, f"camera paused for {app}: {reason}"
        try:
            tags = self._request_json(
                f"{self.vision_config.base_url.rstrip('/')}/api/tags"
            )
        except (OSError, ValueError, urllib.error.URLError) as exc:
            return False, f"Gaming PC Ollama is unavailable: {exc}"
        names = {
            str(model.get("name", ""))
            for model in tags.get("models", [])
            if isinstance(model, dict)
        }
        if self.vision_config.model not in names:
            return False, f"{self.vision_config.model} is not available on gaming-pc"
        return True, "Gaming PC is online and idle"

    def _unload_vision_model(self) -> None:
        """Release only the vision model's VRAM after workload begins."""
        base = self.vision_config.base_url.rstrip("/")
        try:
            loaded = self._request_json(f"{base}/api/ps", timeout=3.0)
            if not any(
                item.get("name") == self.vision_config.model
                for item in loaded.get("models", [])
                if isinstance(item, dict)
            ):
                return
            body = json.dumps(
                {
                    "model": self.vision_config.model,
                    "prompt": "",
                    "stream": False,
                    "keep_alive": 0,
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                f"{base}/api/generate",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=8.0):
                pass
        except (OSError, ValueError, urllib.error.URLError) as exc:
            log.info("could not unload the idle vision model: %s", exc)

    def require_available(self) -> None:
        allowed, reason = self.availability()
        if not allowed:
            raise VisionUnavailableError(reason)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            result = dict(self._snapshot)
        if not self.config.live_enabled:
            result["state"] = "disabled"
            result["reason"] = "live camera monitoring is disabled"
            return result
        allowed, reason = self.availability()
        result["state"] = "ready" if allowed else "paused"
        result["reason"] = reason
        return result

    def _publish(self, **values: Any) -> None:
        with self._lock:
            self._snapshot.update(values)

    def _observe_once(self) -> None:
        allowed, reason = self.availability()
        if not allowed:
            self._publish(state="paused", reason=reason)
            return
        try:
            frame = self.camera.capture()
            description = self.vision.look(
                frame,
                detail=Detail.BRIEF,
                source="camera-live",
                prompt=(
                    "Describe only visible people, objects, and activity in one "
                    "brief sentence. If no person is visible, say so. Do not infer "
                    "identity, intent, or anything outside this frame."
                ),
            )
        except Exception as exc:  # the worker survives transient device/network faults
            log.info("live camera observation paused: %s", exc)
            self._publish(state="paused", reason=str(exc))
            return
        self._publish(
            state="ready",
            reason="Gaming PC is online and idle",
            last_seen=description.at.isoformat(),
            last_description={
                "text": description.text,
                "digest": description.digest,
                "model": description.model,
                "at": description.at.isoformat(),
                "duration_ms": round(description.duration_ms or 0, 1),
            },
        )

    def _run(self) -> None:
        while not self._stop.is_set():
            if self._idle.wait(timeout=5.0) and not self._stop.is_set():
                self._observe_once()
                # Wait in short slices so app activity gates the next capture
                # immediately instead of waiting for the whole interval.
                for _ in range(max(1, self.config.interval_s // 5)):
                    if self._stop.wait(5.0) or not self._idle.is_set():
                        break

    def _guard(self) -> None:
        was_busy = False
        while not self._stop.is_set():
            allowed, reason = self.availability()
            if allowed:
                self._idle.set()
                self._publish(state="ready", reason=reason)
                was_busy = False
            else:
                self._idle.clear()
                self._publish(state="paused", reason=reason)
                if reason.startswith("camera paused for") and not was_busy:
                    self._unload_vision_model()
                was_busy = reason.startswith("camera paused for")
            self._stop.wait(5.0)

    def start(self) -> None:
        if not self.config.live_enabled or self._guard_thread is not None:
            return
        self._stop.clear()
        self._guard_thread = threading.Thread(
            target=self._guard, name="kai-camera-workload-gate", daemon=True
        )
        self._observer_thread = threading.Thread(
            target=self._run, name="kai-camera-monitor", daemon=True
        )
        self._guard_thread.start()
        self._observer_thread.start()
        log.info(
            "live camera monitor started (%ss interval; PC workload gate required)",
            self.config.interval_s,
        )

    def close(self) -> None:
        self._stop.set()
        for thread in (self._guard_thread, self._observer_thread):
            if thread is not None:
                thread.join(timeout=5)
        self._guard_thread = None
        self._observer_thread = None
