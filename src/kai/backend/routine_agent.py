"""Daily, read-only fleet check with a proactive frontend briefing."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from kai.logging import get_logger

log = get_logger(__name__)


class BriefingBus:
    """Fan out the latest routine-agent briefing to connected WebSocket clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest: dict[str, Any] | None = None
        self._subscribers: set[
            tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]
        ] = set()

    def publish(self, briefing: dict[str, Any]) -> None:
        with self._lock:
            self._latest = dict(briefing)
            subscribers = list(self._subscribers)
        for loop, queue in subscribers:
            loop.call_soon_threadsafe(_offer, queue, dict(briefing))

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=4)
        entry = (loop, queue)
        with self._lock:
            self._subscribers.add(entry)
            latest = dict(self._latest) if self._latest else None
        try:
            if latest:
                yield latest
            while True:
                yield await queue.get()
        finally:
            with self._lock:
                self._subscribers.discard(entry)


def _offer(queue: asyncio.Queue[dict[str, Any]], value: dict[str, Any]) -> None:
    try:
        queue.put_nowait(value)
    except asyncio.QueueFull:
        with contextlib.suppress(asyncio.QueueEmpty):
            queue.get_nowait()
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(value)


class DailyRoutineAgent:
    """Check the Venus/PC link daily and publish a compact status briefing."""

    def __init__(
        self,
        fleet: Any,
        briefings: BriefingBus,
        *,
        interval_s: float = 86400.0,
        first_run_s: float = 60.0,
    ) -> None:
        self.fleet = fleet
        self.briefings = briefings
        self.interval_s = max(60.0, interval_s)
        self.first_run_s = max(0.0, first_run_s)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._run_lock = threading.Lock()

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="kai-daily-routine-agent", daemon=True
        )
        self._thread.start()

    def _run(self) -> None:
        if self._stop.wait(self.first_run_s):
            return
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                # A temporary link or probe failure is reported by the next
                # snapshot; it must not kill the daily worker.
                log.exception("daily fleet health briefing failed")
            if self._stop.wait(self.interval_s):
                return

    def run_once(self) -> dict[str, Any]:
        if not self._run_lock.acquire(blocking=False):
            return {"status": "already_running"}
        try:
            snapshot = self.fleet.snapshot()
            pc = snapshot.get("gaming_pc", {})
            mode = snapshot.get("link_mode", "offline")
            if not pc.get("online") or mode == "offline":
                status = "offline"
                line = (
                    "Gaming PC is offline; Venus is running without the "
                    "remote vision link."
                )
            elif mode == "direct_2_5gbe":
                status = "direct"
                line = "Venus to Gaming PC direct 2.5 GbE link is responding."
            elif mode == "tailscale":
                status = "fallback"
                line = (
                    "Gaming PC is reachable over Tailscale; direct 2.5 GbE "
                    "is unavailable."
                )
            else:
                status = "reachable"
                line = "Gaming PC is reachable; link mode could not be identified."

            gpu = pc.get("gpu_utilization_percent")
            if gpu is not None:
                line += f" Gaming PC GPU utilization is {gpu:g}%."
            briefing = {
                "type": "routine_briefing",
                "status": status,
                "text": line,
                "created_at": datetime.now(UTC).isoformat(),
                "link_mode": mode,
                "fleet": snapshot,
            }
            self.briefings.publish(briefing)
            return briefing
        finally:
            self._run_lock.release()

    def close(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=5.0)
        self._thread = None
