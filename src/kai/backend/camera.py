"""Explicit, single-frame capture from a local V4L2 camera.

The camera is opened only when a caller invokes the capture endpoint. Frames
stay in memory and are handed directly to vision; this module never saves them.
"""

from __future__ import annotations

import re
import shutil
import stat
import subprocess
import threading
from pathlib import Path

from kai.config import CameraConfig
from kai.errors import CameraUnavailableError
from kai.vision.models import MAX_BYTES


class CameraCapture:
    """Capture one JPEG frame with ffmpeg's V4L2 input."""

    def __init__(self, config: CameraConfig) -> None:
        self.device = config.device
        self.width = config.width
        self.height = config.height
        self.timeout_s = config.timeout_s
        self._lock = threading.Lock()

    def input_command(self) -> list[str]:
        """Validate the configured V4L2 device for both capture paths."""
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise CameraUnavailableError("ffmpeg is not installed on this host")

        try:
            device = self.device.resolve(strict=True)
            mode = device.stat().st_mode
        except OSError as exc:
            raise CameraUnavailableError(
                f"camera device {self.device} is unavailable: {exc.strerror}"
            ) from exc
        if device.parent != Path("/dev") or not re.fullmatch(r"video\d+", device.name):
            raise CameraUnavailableError(
                f"{self.device} does not resolve to a V4L2 video device"
            )
        if not stat.S_ISCHR(mode):
            raise CameraUnavailableError(f"{device} is not a character device")

        return [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "v4l2",
            "-input_format",
            "mjpeg",
            "-video_size",
            f"{self.width}x{self.height}",
            "-i",
            str(device),
        ]

    def capture(self) -> bytes:
        """Return a single frame, without writing it to disk."""
        device = self.device
        command = self.input_command() + [
            "-frames:v",
            "1",
            "-an",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-q:v",
            "4",
            "pipe:1",
        ]

        with self._lock:
            try:
                result = subprocess.run(
                    command,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=self.timeout_s,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise CameraUnavailableError(
                    f"camera did not produce a frame within {self.timeout_s:g}s"
                ) from exc
            except OSError as exc:
                raise CameraUnavailableError(
                    f"could not run ffmpeg for {device}: {exc}"
                ) from exc

        if result.returncode != 0 or not result.stdout:
            lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
            detail = lines[-1][:240] if lines else "no frame was returned"
            raise CameraUnavailableError(f"could not capture from {device}: {detail}")
        if len(result.stdout) > MAX_BYTES:
            limit_mb = MAX_BYTES // (1024 * 1024)
            raise CameraUnavailableError(
                f"captured frame exceeds the {limit_mb} MB image limit"
            )
        return result.stdout
