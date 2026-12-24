"""Fail-closed policy and optional live observations for the Venus camera.

Frames exist only while an individual inference is running. The latest text
result and availability state live in memory and disappear on restart.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import Future
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from kai.backend.direction import Direction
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
        control_path: Path | None = None,
    ) -> None:
        self.config = config
        self.vision_config = vision_config
        self.nodes_config = nodes_config
        self.camera = camera
        self.vision = vision
        self.control_path = control_path
        self._lock = threading.Lock()
        self._control_lock = threading.Lock()
        self._stop = threading.Event()
        self._idle = threading.Event()
        self._direction_until = 0.0
        self.direction = Direction(camera, self._direction_allowed)
        self._guard_thread: threading.Thread | None = None
        self._observer_thread: threading.Thread | None = None
        self._pending_vision: Future | None = None
        self._capturing = False
        self._reasoning_active = False
        self._manual_vision_count = 0
        self._manual_pc_stop = False
        self._enabled = bool(config.live_enabled)
        self._paused = False
        if control_path is not None and control_path.exists():
            try:
                control = json.loads(control_path.read_text(encoding="utf-8"))
                if (
                    not isinstance(control, dict)
                    or not isinstance(control.get("enabled"), bool)
                    or not isinstance(control.get("paused"), bool)
                    or not isinstance(control.get("pc_ai_stopped", False), bool)
                ):
                    raise ValueError("invalid camera control state")
                self._enabled = control["enabled"]
                self._paused = control["paused"]
                self._manual_pc_stop = control.get("pc_ai_stopped", False)
            except (OSError, ValueError):
                self._enabled = False  # corrupt privacy setting fails closed
                self._paused = True
                self._manual_pc_stop = True
        self._snapshot: dict[str, Any] = {
            "state": "disabled",
            "reason": "live camera monitoring is disabled",
            "last_seen": None,
            "last_description": None,
            "repeat_count": 0,
            "vision_queue_latency_ms": None,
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
        with self._lock:
            if self._manual_pc_stop:
                return False, "camera paused for manually stopped PC AI"
            if self._reasoning_active:
                return False, "camera waiting for Deep Think to release the GPU"
        if not self.config.workload_url:
            return False, "Gaming PC workload monitor is not configured"
        vision_urls = [
            url.rstrip("/")
            for url in (
                self.vision_config.base_url,
                getattr(self.vision_config, "fallback_base_url", ""),
            )
            if url
        ]
        if not self.vision.available or not vision_urls:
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
            workload = self._request_json(self.config.workload_url, timeout=4.5)
        except (OSError, ValueError, urllib.error.URLError):
            return False, "Gaming PC workload status is unavailable"
        evidence = self._workload_evidence(workload)
        if evidence["gpu_eligible"] is not True:
            return False, f"camera paused for PC workload: {evidence['reason']}"
        failures = []
        for base in vision_urls:
            try:
                tags = self._request_json(f"{base}/api/tags")
            except (OSError, ValueError, urllib.error.URLError) as exc:
                failures.append(str(exc))
                continue
            names = {
                str(model.get("name", ""))
                for model in tags.get("models", [])
                if isinstance(model, dict)
            }
            if self.vision_config.model in names:
                return True, "Gaming PC is online and idle"
        if failures and len(failures) == len(vision_urls):
            return False, "Gaming PC Ollama is unavailable: " + "; ".join(failures)
        return False, f"{self.vision_config.model} is not available on gaming-pc"

    def workload_snapshot(self) -> dict[str, Any]:
        """Read workload telemetry alone, even while the camera is disabled."""
        if self._pc_ai_stopped():
            return self._missing_workload("AI use paused manually") | {
                "state": "paused",
                "busy": True,
            }
        if not self.config.workload_url:
            return self._missing_workload(
                "Gaming PC workload monitor is not configured"
            )
        try:
            data = self._request_json(self.config.workload_url, timeout=4.5)
        except (OSError, ValueError, urllib.error.URLError):
            return self._missing_workload("Gaming PC workload endpoint is unavailable")
        evidence = self._workload_evidence(data)
        if self._pc_ai_stopped():
            evidence.update(
                state="paused",
                busy=True,
                gpu_eligible=False,
                reason="AI use paused manually",
            )
        return evidence

    def _pc_ai_stopped(self) -> bool:
        with self._lock:
            return self._manual_pc_stop

    @staticmethod
    def _missing_workload(reason: str) -> dict[str, Any]:
        return {
            "state": "unavailable",
            "busy": None,
            "gpu_eligible": False,
            "reason": reason,
            "sampled_at": None,
            "age_seconds": None,
            "gpu_state": "unavailable",
            "external_gpu_state": "unavailable",
            "cpu_state": "unavailable",
            "ram_state": "unavailable",
            "vram_state": "unsupported",
            "vram_capacity_state": "unavailable",
            "fps_state": "unsupported",
        }

    @staticmethod
    def _workload_evidence(data: dict[str, Any]) -> dict[str, Any]:
        """Whitelist status fields; old sharing signals cannot admit work."""
        busy = data.get("busy")
        if not isinstance(busy, bool):
            return {
                "state": "unknown",
                "busy": None,
                "reason": "workload response has no definite busy state",
                "gpu_eligible": False,
                "gpu_state": "unavailable",
                "external_gpu_state": "unavailable",
                "cpu_state": "unavailable",
                "ram_state": "unavailable",
                "vram_state": "unsupported",
                "vram_capacity_state": "unavailable",
                "fps_state": "unsupported",
            }
        sampled_at = data.get("sampled_at")
        try:
            measured = datetime.fromisoformat(str(sampled_at).replace("Z", "+00:00"))
            if measured.tzinfo is None:
                raise ValueError("sample has no timezone")
        except (TypeError, ValueError):
            measured = None
        reported_age = data.get("age_seconds")
        if "age_seconds" in data:
            # The PC monitor calculates age on the same clock that stamps its
            # sample. Comparing sampled_at to Venus' wall clock can reject a
            # genuinely fresh sample when the two hosts' clocks differ.
            age = (
                float(reported_age)
                if measured is not None
                and isinstance(reported_age, (int, float))
                and not isinstance(reported_age, bool)
                and reported_age == reported_age
                and 0 <= reported_age < float("inf")
                else None
            )
        else:
            # Compatibility for older monitors without a PC-calculated age.
            age = (
                (datetime.now(UTC) - measured.astimezone(UTC)).total_seconds()
                if measured is not None
                else None
            )
        fresh = age is not None and 0 <= age <= 12
        external = data.get("external_gpu_utilization_percent")
        attributed = (
            data.get("gpu_attribution") == "excludes_kai_model_processes"
            and isinstance(external, (int, float))
            and not isinstance(external, bool)
            and 0 <= external <= 100
        )
        eligible = (
            fresh and busy is False and data.get("gpu_eligible") is True and attributed
        )
        state = (
            "unknown"
            if age is None
            else "stale"
            if not fresh
            else "busy"
            if busy
            else "idle"
            if eligible
            else "unknown"
        )
        reason = str(data.get("reason") or "workload telemetry")
        if not fresh:
            reason = "workload sample is stale or has no valid timestamp"
        elif not busy and not eligible:
            reason = "GPU sharing eligibility is unverified: " + reason

        def metric_state(value: Any) -> str:
            if age is None:
                return "unavailable"
            if not fresh:
                return "stale"
            return "fresh" if value is not None else "unavailable"

        external_value = external if fresh and attributed else None
        return {
            "state": state,
            "busy": busy if fresh else None,
            "gpu_eligible": eligible,
            "reason": reason,
            "sampled_at": sampled_at if age is not None else None,
            "age_seconds": round(age, 1) if age is not None and age >= 0 else None,
            "gpu_name": data.get("gpu_name"),
            "gpu_utilization_percent": data.get("gpu_utilization_percent")
            if fresh
            else None,
            "gpu_state": metric_state(data.get("gpu_utilization_percent")),
            "external_gpu_utilization_percent": external_value,
            "external_gpu_state": metric_state(external_value),
            "gpu_attribution": data.get("gpu_attribution") if fresh else "unavailable",
            "gpu_unavailable_reason": data.get("gpu_unavailable_reason"),
            "yield_requested": fresh and data.get("yield_requested") is True,
            "cpu_utilization_percent": data.get("cpu_utilization_percent")
            if fresh
            else None,
            "cpu_state": metric_state(data.get("cpu_utilization_percent")),
            "ram_used_mib": data.get("ram_used_mib") if fresh else None,
            "ram_available_mib": data.get("ram_available_mib") if fresh else None,
            "ram_state": metric_state(data.get("ram_available_mib")),
            "vram_used_mib": None,
            "vram_capacity_mib": data.get("vram_capacity_mib") if fresh else None,
            "vram_capacity_state": metric_state(data.get("vram_capacity_mib")),
            "vram_state": "unsupported",
            "fps": None,
            "fps_state": "unsupported",
        }

    def _unload_vision_model(self) -> None:
        """Release only the vision model's VRAM after workload begins."""
        base = self.vision.active_endpoint or self.vision_config.base_url.rstrip("/")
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
            enabled = self._enabled
            paused = self._paused
        result["enabled"] = enabled
        result["camera_active"] = result["state"] in ("capturing", "queued")
        result["presence"] = "unknown"
        result["presence_confidence"] = 0.0
        if not enabled:
            result["state"] = "disabled"
            result["reason"] = "live camera monitoring is disabled"
            return result
        if paused:
            result["state"] = "paused"
            result["reason"] = "paused by the user"
            return result
        allowed, reason = self.availability()
        if not allowed:
            result["state"] = (
                "busy"
                if reason.startswith(("camera paused for", "camera waiting for"))
                else "unavailable"
            )
        elif result["last_seen"] is None:
            result["state"] = "unknown"
        else:
            seen = datetime.fromisoformat(result["last_seen"])
            result["state"] = (
                "stale"
                if datetime.now(UTC) - seen
                > timedelta(seconds=max(30, self.config.interval_s * 2))
                else "ready"
            )
        result["reason"] = reason
        if result["state"] == "unknown":
            result["reason"] = "no camera observation yet; " + reason
        if result["state"] == "stale":
            result["reason"] = "last observation is stale"
        if result["state"] == "ready" and result["last_description"]:
            text = result["last_description"]["text"].strip().lower()
            if any(
                phrase in text
                for phrase in (
                    "no person is visible",
                    "no people are visible",
                    "no one is visible",
                    "nobody is visible",
                )
            ):
                result["presence"] = "absent"
                result["presence_confidence"] = 0.7
            elif any(
                phrase in text
                for phrase in (
                    "a person is visible",
                    "one person is visible",
                    "a person sitting",
                    "a person standing",
                )
            ):
                result["presence"] = "present"
                result["presence_confidence"] = 0.7
        return result

    def metrics_snapshot(self) -> dict[str, Any]:
        """Return observed values without making network calls."""
        with self._lock:
            return dict(self._snapshot)

    def recent_observation(self) -> tuple[str, float] | None:
        """Return only a fresh, opted-in description for ephemeral chat context."""
        with self._lock:
            if (
                not self._enabled
                or self._paused
                or self._manual_pc_stop
                or self._reasoning_active
                or self._snapshot.get("state") != "ready"
            ):
                return None
            description = self._snapshot.get("last_description")
            last_seen = self._snapshot.get("last_seen")
            if not isinstance(description, dict) or not isinstance(last_seen, str):
                return None
            try:
                observed_at = datetime.fromisoformat(last_seen)
                if observed_at.tzinfo is None:
                    return None
                age = (datetime.now(UTC) - observed_at.astimezone(UTC)).total_seconds()
            except (TypeError, ValueError):
                return None
            if age < 0 or age > max(30, self.config.interval_s * 2):
                return None
            text = description.get("text")
            if not isinstance(text, str) or not text.strip():
                return None
            return text.strip(), age

    def _publish(self, **values: Any) -> None:
        with self._lock:
            self._snapshot.update(values)

    def _observation_enabled(self) -> bool:
        with self._lock:
            return (
                self._enabled
                and not self._paused
                and not self._reasoning_active
                and not self._manual_pc_stop
            )

    def _direction_allowed(self) -> bool:
        return (
            not self._stop.is_set()
            and self._idle.is_set()
            and time.monotonic() < self._direction_until
            and self._observation_enabled()
            and self.reasoning_available()
        )

    def reasoning_available(self) -> bool:
        with self._lock:
            return not (
                self._manual_pc_stop
                or self._reasoning_active
                or self._capturing
                or self._manual_vision_count
                or (
                    self._pending_vision is not None and not self._pending_vision.done()
                )
            )

    def reserve_reasoning(self) -> bool:
        """Reserve the PC GPU against this process's vision work."""
        with self._lock:
            if (
                self._manual_pc_stop
                or self._reasoning_active
                or self._capturing
                or self._manual_vision_count
                or (
                    self._pending_vision is not None and not self._pending_vision.done()
                )
            ):
                return False
            self._reasoning_active = True
            self._idle.clear()
            return True

    def release_reasoning(self) -> None:
        with self._lock:
            self._reasoning_active = False

    def stop_pc_ai(self) -> dict[str, Any]:
        """Stop new admissions; let in-flight work finish before model release."""
        with self._lock:
            self._manual_pc_stop = True
        self._idle.clear()
        self._persist_control()
        return {"state": "paused", "reason": "AI use paused manually"}

    def resume_pc_ai(self) -> dict[str, Any]:
        with self._lock:
            self._manual_pc_stop = False
        self._persist_control()
        return {
            "state": "checking",
            "reason": "fresh GPU evidence required before admission",
        }

    @contextmanager
    def vision_lease(self):
        """Keep an explicit vision request and Deep Think from overlapping."""
        with self._lock:
            if self._manual_pc_stop:
                raise VisionUnavailableError("Gaming PC AI was stopped manually")
            if self._reasoning_active:
                raise VisionUnavailableError("Gaming PC GPU is reserved for Deep Think")
            if self._capturing or self._manual_vision_count:
                raise VisionUnavailableError("Another camera request is already active")
            if self._pending_vision is not None and not self._pending_vision.done():
                raise VisionUnavailableError(
                    "A camera observation is already in progress"
                )
            self._manual_vision_count += 1
        try:
            yield
        finally:
            with self._lock:
                self._manual_vision_count -= 1

    def _persist_control(self) -> None:
        if self.control_path is None:
            return
        with self._control_lock:
            with self._lock:
                control = {
                    "enabled": self._enabled,
                    "paused": self._paused,
                    "pc_ai_stopped": self._manual_pc_stop,
                }
            try:
                self.control_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.control_path.with_suffix(
                    self.control_path.suffix + ".tmp"
                )
                temporary.write_text(json.dumps(control), encoding="utf-8")
                os.chmod(temporary, 0o600)
                os.replace(temporary, self.control_path)
            except OSError as exc:
                log.warning("camera control could not be persisted: %s", exc)

    def set_enabled(self, enabled: bool) -> bool:
        """Toggle periodic observations without weakening their workload gate."""
        with self._lock:
            self._enabled = bool(enabled)
            if not enabled:
                self._direction_until = 0.0
                self._snapshot.update(
                    state="disabled",
                    reason="live camera monitoring is disabled",
                    last_description=None,
                    repeat_count=0,
                )
        if enabled and not self._paused:
            self._idle.set()
        else:
            self._idle.clear()
            with self._lock:
                pending = self._pending_vision
                self._pending_vision = None
            if pending is not None:
                pending.cancel()
        self._persist_control()
        return enabled

    def set_paused(self, paused: bool) -> bool:
        """Pause captures immediately and persist the user's choice."""
        with self._lock:
            self._paused = bool(paused)
            if paused:
                self._direction_until = 0.0
            pending = self._pending_vision if paused else None
            if paused:
                self._pending_vision = None
        if pending is not None:
            pending.cancel()
        if paused:
            self._idle.clear()
        self._persist_control()
        return paused

    def _observe_once(self) -> None:
        with self._lock:
            if (
                not self._enabled
                or self._paused
                or self._reasoning_active
                or self._manual_pc_stop
                or self._manual_vision_count > 0
            ):
                return
            if self._pending_vision is not None and not self._pending_vision.done():
                return
        allowed, reason = self.availability()
        if not allowed:
            self._publish(state="paused", reason=reason)
            return
        with self._lock:
            if (
                not self._enabled
                or self._paused
                or self._reasoning_active
                or self._manual_pc_stop
                or self._manual_vision_count > 0
            ):
                return  # state may change while availability probes
            self._capturing = True
        try:
            self._publish(state="capturing", reason="capturing one transient frame")
            frame = self.camera.capture()
            if not self._observation_enabled():
                return  # the user's stop won the race; drop this frame
            submit = getattr(self.vision, "submit", None)
            prompt = (
                "Describe only visible people, objects, and activity in one "
                "brief sentence. If no person is visible, say so. Do not infer "
                "identity, intent, or anything outside this frame."
            )
            if callable(submit):
                future = submit(
                    frame, detail=Detail.BRIEF, source="camera-live", prompt=prompt
                )
                with self._lock:
                    if not self._enabled or self._paused or self._manual_pc_stop:
                        future.cancel()  # type: ignore[unreachable]  # user may stop during submit
                        return
                    self._pending_vision = future
                self._publish(state="queued", reason="camera frame queued for vision")
                future.add_done_callback(self._vision_completed)
                return
            description = self.vision.look(
                frame, detail=Detail.BRIEF, source="camera-live", prompt=prompt
            )
        except Exception as exc:  # the worker survives transient device/network faults
            log.info("live camera observation paused: %s", exc)
            self._publish(state="paused", reason=str(exc))
            return
        finally:
            with self._lock:
                self._capturing = False
        self._record_description(description)

    def _vision_completed(self, future: Future) -> None:
        with self._lock:
            if self._pending_vision is future:
                self._pending_vision = None
            enabled = self._enabled and not self._paused and not self._manual_pc_stop
        if not enabled or future.cancelled():
            return
        try:
            description = future.result()
        except Exception as exc:
            log.info("queued live camera observation paused: %s", exc)
            self._publish(state="paused", reason=str(exc))
            return
        self._record_description(description)

    def _record_description(self, description: Any) -> None:
        with self._lock:
            if (
                not self._enabled
                or self._paused
                or self._reasoning_active
                or self._manual_pc_stop
            ):
                return
            previous = self._snapshot["last_description"]
            repeated = (
                previous is not None
                and previous["text"].strip().casefold()
                == description.text.strip().casefold()
            )
            count = self._snapshot["repeat_count"] + 1 if repeated else 0
            self._snapshot.update(
                state="ready",
                reason="Gaming PC is online and idle",
                last_seen=description.at.isoformat(),
                repeat_count=count,
                vision_queue_latency_ms=(
                    round(description.queue_latency_ms, 2)
                    if getattr(description, "queue_latency_ms", None) is not None
                    else None
                ),
                last_description=previous
                if repeated
                else {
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
        was_yield = False
        was_manual_stop = False
        while not self._stop.is_set():
            workload = self.workload_snapshot()
            yielding = workload.get("yield_requested") is True
            with self._lock:
                active = (
                    self._reasoning_active
                    or self._capturing
                    or self._manual_vision_count > 0
                    or (
                        self._pending_vision is not None
                        and not self._pending_vision.done()
                    )
                )
                manual_stop = self._manual_pc_stop
            if manual_stop and not active and not was_manual_stop:
                self._unload_vision_model()
            was_manual_stop = manual_stop and not active
            if yielding and not was_yield and not active:
                self._unload_vision_model()
            was_yield = yielding and not active
            with self._lock:
                enabled = (
                    self._enabled and not self._paused and not self._manual_pc_stop
                )
            if not enabled:
                self._idle.clear()
                self._stop.wait(1.0)
                continue
            checked = time.monotonic()
            allowed, reason = self.availability()
            if allowed:
                self._direction_until = checked + 8.0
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
        if self._guard_thread is not None:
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
            "camera monitor control started (enabled=%s, %ss interval; "
            "PC workload gate required)",
            self._enabled,
            self.config.interval_s,
        )

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            pending = self._pending_vision
            self._pending_vision = None
        if pending is not None:
            pending.cancel()
        if self._guard_thread is not None:
            self._guard_thread.join(timeout=5)
        if self._observer_thread is not None:
            # Wake the observer after the guard stops changing the idle flag.
            # _run checks _stop before any observation. Clear before reuse.
            self._idle.set()
            self._observer_thread.join(timeout=5)
            self._idle.clear()
        self._guard_thread = None
        self._observer_thread = None
