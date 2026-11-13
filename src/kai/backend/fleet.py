"""Best-effort fleet telemetry for Venus and the Gaming PC.

Metrics are snapshots, not health gates: missing remote telemetry is reported
as unavailable and never blocks inference or the liveness endpoint.
"""

from __future__ import annotations

import ipaddress
import json
import subprocess
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from kai.backend.camera_monitor import CameraMonitor


def _http_json(url: str, timeout: float = 1.5) -> dict[str, Any] | None:
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body if isinstance(body, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def _gpu_utilization() -> float | None:
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=True,
        )
        return float(result.stdout.strip().splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def _link_mode(url: str, reachable: bool, config: Any) -> str:
    if not reachable:
        return "offline"
    host = (urlsplit(url).hostname or "").lower()
    if host == config.backend.gaming_pc_direct_host.lower():
        return "direct_2_5gbe"
    if host == config.backend.gaming_pc_tailscale_host.lower():
        return "tailscale"
    if host.endswith(".ts.net"):
        return "tailscale"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "unknown"
    if address in ipaddress.ip_network("100.64.0.0/10"):
        return "tailscale"
    return "unknown"


class FleetMonitor:
    """Collect a non-blocking snapshot from local GPU, PC monitor, and camera."""

    def __init__(self, config: Any, camera_monitor: Any) -> None:
        self._config = config
        self._camera_monitor = camera_monitor

    def snapshot(self) -> dict[str, Any]:
        vision_url = (
            self._config.vision.base_url or self._config.brain.base_url
        ).rstrip("/")
        fallback_url = getattr(self._config.vision, "fallback_base_url", "").rstrip("/")
        workload_url = self._config.camera.workload_url
        # Windows samples foreground activity and its selected GPU in series.
        # Keep the other fleet probes fast, but allow this safety endpoint to
        # finish rather than reporting an idle PC as unreachable.
        pc = _http_json(workload_url, timeout=4.5) if workload_url else None
        workload = (
            CameraMonitor._workload_evidence(pc)
            if pc
            else {"state": "unavailable", "gpu_eligible": False}
        )
        vision = _http_json(f"{vision_url}/api/tags") if vision_url else None
        active_url = vision_url if vision is not None else ""
        if vision is None and fallback_url and fallback_url != vision_url:
            vision = _http_json(f"{fallback_url}/api/tags")
            if vision is not None:
                active_url = fallback_url
        vision_ok = vision is not None
        camera_state = self._camera_monitor.metrics_snapshot()
        description = camera_state.get("last_description") or {}
        return {
            "venus": {"gpu_utilization_percent": _gpu_utilization()},
            "gaming_pc": {
                "online": vision_ok or pc is not None,
                "gpu_utilization_percent": workload.get("gpu_utilization_percent"),
                "external_gpu_utilization_percent": workload.get(
                    "external_gpu_utilization_percent"
                ),
                "gpu_name": workload.get("gpu_name"),
                "gpu_attribution": workload.get("gpu_attribution"),
                "gpu_eligible": workload.get("gpu_eligible") is True,
                "workload_state": workload.get("state"),
                "sampled_at": workload.get("sampled_at"),
                "age_seconds": workload.get("age_seconds"),
                "cpu_utilization_percent": workload.get("cpu_utilization_percent"),
                "ram_used_mib": workload.get("ram_used_mib"),
                "ram_available_mib": workload.get("ram_available_mib"),
                "vision_queue_latency_ms": camera_state.get("vision_queue_latency_ms"),
                "vision_inference_latency_ms": description.get("duration_ms"),
                "workload_busy": workload.get("busy"),
            },
            "link_mode": _link_mode(active_url, vision_ok, self._config)
            if active_url
            else "offline",
        }
