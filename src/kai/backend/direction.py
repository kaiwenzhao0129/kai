"""Transient, low-resolution movement estimates for the 2D portrait."""

from __future__ import annotations

import os
import select
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any

from kai.errors import CameraUnavailableError

WIDTH, HEIGHT = 64, 36
SIZE = WIDTH * HEIGHT


def movement(before: bytes, after: bytes) -> tuple[float, float] | None:
    """Ignore isolated pixels, exposure changes and competing distant movement."""
    if len(before) != SIZE or len(after) != SIZE:
        return None
    change = round((sum(after) - sum(before)) / SIZE)
    points = []
    for i, (a, b) in enumerate(zip(before, after, strict=True)):
        if abs(b - a - change) >= 20:
            points.append((i % WIDTH, i // WIDTH))
    if not 12 <= len(points) <= SIZE * 0.4:
        return None
    x = sum(p[0] for p in points) / len(points)
    y = sum(p[1] for p in points) / len(points)
    if sum(abs(px - x) <= 14 for px, _ in points) < len(points) * 0.65:
        return None
    return (round(2 * x / (WIDTH - 1) - 1, 3), round(2 * y / (HEIGHT - 1) - 1, 3))


class Direction:
    """One short renewable lease. Never save or serve pixels."""

    def __init__(self, camera: Any, allowed: Callable[[], bool]) -> None:
        self.camera = camera
        self.allowed = allowed
        self.lock = threading.Lock()
        self.until = self.retry = self.updated = 0.0
        self.worker: threading.Thread | None = None
        self.target: tuple[float, float] | None = None

    def poll(self) -> dict:
        now = time.monotonic()
        with self.lock:
            if not self.allowed():
                self.until = 0
                self.target = None
                return {"state": "paused"}
            if now < self.retry:
                return {"state": "unavailable"}
            self.until = now + 1.0
            if not self.worker or not self.worker.is_alive():
                self.worker = threading.Thread(target=self.run, daemon=True)
                self.worker.start()
            if self.target and now - self.updated < 0.25:
                return {"state": "moving", "x": self.target[0], "y": self.target[1]}
            return {"state": "waiting"}

    def active(self) -> bool:
        return time.monotonic() < self.until and self.allowed()

    def run(self) -> None:
        try:
            with self.camera._lock:
                if not self.active():
                    return
                cmd = self.camera.input_command() + [
                    "-an",
                    "-vf",
                    "fps=8,scale=64:36:flags=area,format=gray",
                    "-threads",
                    "1",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ]
                with subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    bufsize=0,
                ) as proc:
                    try:
                        assert proc.stdout is not None
                        self.read(proc.stdout.fileno())
                    finally:
                        proc.kill()
        except (OSError, CameraUnavailableError):
            self.retry = time.monotonic() + 5
        finally:
            with self.lock:
                self.target = None

    def read(self, fd: int) -> None:
        previous = current = b""
        deadline = time.monotonic() + 3
        while self.active():
            if time.monotonic() > deadline:
                raise OSError("camera stalled")
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            chunk = os.read(fd, SIZE - len(current))
            if not chunk:
                raise OSError("camera unavailable")
            current += chunk
            if len(current) == SIZE:
                point = movement(previous, current)
                if point and self.active():
                    with self.lock:
                        self.target = point
                        self.updated = time.monotonic()
                previous, current = current, b""
                deadline = time.monotonic() + 3
