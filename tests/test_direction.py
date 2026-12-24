"""Synthetic movement and camera policy checks without a physical camera."""

import threading
import time
from types import SimpleNamespace

from kai.backend.camera_monitor import CameraMonitor
from kai.backend.direction import SIZE, Direction, movement
from kai.config import CameraConfig


def block(x, y):
    frame = bytearray(SIZE)
    for row in range(y, y + 6):
        start = row * 64 + x
        frame[start : start + 8] = bytes([160]) * 8
    return bytes(frame)


def test_direction_filters_and_axes():
    empty = bytes(SIZE)
    assert movement(empty, empty) is None
    assert movement(empty, bytes([120]) * SIZE) is None
    assert movement(empty, bytes([90]) + empty[1:]) is None
    assert movement(empty, b"") is None
    assert movement(block(1, 4), block(50, 5)) is None
    left = movement(block(4, 5), block(7, 5))
    right = movement(block(49, 24), block(52, 24))
    assert left and right
    assert -1 < left[0] < 0 < right[0] < 1
    assert -1 < left[1] < 0 < right[1] < 1


def test_no_capture_when_closed_or_unavailable():
    calls = []

    def missing():
        calls.append(True)
        raise OSError("no device")

    device = SimpleNamespace(_lock=threading.Lock(), input_command=missing)
    allowed = False
    sensor = Direction(device, lambda: allowed)
    assert sensor.poll() == {"state": "paused"}
    assert not calls
    allowed = True
    sensor.poll()
    sensor.worker.join(2)
    assert sensor.poll() == {"state": "unavailable"}
    assert calls == [True]
    sensor.until = 0
    assert not sensor.active()


def test_direction_requires_fresh_workload_and_yields_camera():
    monitor = CameraMonitor(CameraConfig(live_enabled=True), None, None, None, None)
    monitor._idle.set()
    assert not monitor._direction_allowed()
    monitor._direction_until = time.monotonic() + 5
    assert monitor._direction_allowed()
    for flag in (
        "_paused",
        "_manual_pc_stop",
        "_capturing",
        "_reasoning_active",
        "_manual_vision_count",
    ):
        setattr(monitor, flag, True)
        assert not monitor._direction_allowed()
        setattr(monitor, flag, False)
    monitor._idle.clear()
    assert not monitor._direction_allowed()
    monitor._idle.set()
    monitor.set_enabled(False)
    assert not monitor._direction_allowed()
