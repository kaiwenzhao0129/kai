#!/usr/bin/env python3
"""Apply authenticated Kai device state to Venus's local audio/display session."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def _profile() -> None:
    path = Path(
        os.environ.get("KAI_PERIPHERAL_ENV", "~/.config/kai/peripherals.env")
    ).expanduser()
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _run(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "command failed").strip())
    return result.stdout.strip()


def _read_state() -> dict:
    url = os.environ.get("KAI_DEVICE_URL", "http://127.0.0.1:8765/device")
    token = os.environ.get("KAI_AUTH_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError(
            "KAI_AUTH_TOKEN must be set in the protected peripheral profile"
        )
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=5) as response:
        state = json.loads(response.read().decode("utf-8"))
    if not isinstance(state, dict) or not isinstance(state.get("revision"), int):
        raise RuntimeError("backend returned an invalid device state")
    return state


def _apply(state: dict) -> None:
    _run(
        "wpctl",
        "set-mute",
        "@DEFAULT_AUDIO_SINK@",
        "0" if state["audio_output_enabled"] else "1",
    )
    _run(
        "wpctl",
        "set-volume",
        "@DEFAULT_AUDIO_SINK@",
        f"{state['audio_output_volume_percent']}%",
    )
    _run(
        "wpctl",
        "set-mute",
        "@DEFAULT_AUDIO_SOURCE@",
        "0" if state["audio_input_enabled"] else "1",
    )
    level = state["display_dimming_percent"]
    try:
        _run("brightnessctl", "--class=backlight", "set", f"{level}%")
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        try:
            _run("ddcutil", "setvcp", "10", str(level), "--noverify")
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            # External monitors often expose neither a kernel backlight nor
            # DDC/CI. Keep the remaining audio and power controls usable.
            print(
                f"kai-hardware-map: display brightness unavailable: {exc}",
                file=sys.stderr,
            )

    output = os.environ.get("KAI_DISPLAY_OUTPUT", "").strip()
    backend = os.environ.get("KAI_DISPLAY_BACKEND", "auto").strip().lower()
    enabled = bool(state["display_power_on"])
    if backend in ("auto", "wayland") and output:
        try:
            _run("wlr-randr", "--output", output, "--on" if enabled else "--off")
            return
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            if backend == "wayland":
                raise
    if backend in ("auto", "x11"):
        _run("xset", "dpms", "force", "on" if enabled else "off")
    else:
        raise RuntimeError("set KAI_DISPLAY_BACKEND to auto, wayland, or x11")


def main() -> int:
    _profile()
    interval = float(os.environ.get("KAI_HARDWARE_MAP_INTERVAL", "0.75"))
    if not 0.2 <= interval <= 10:
        raise RuntimeError(
            "KAI_HARDWARE_MAP_INTERVAL must be between 0.2 and 10 seconds"
        )
    applied_controls: tuple | None = None
    while True:
        try:
            state = _read_state()
            controls = (
                state["audio_output_enabled"],
                state["audio_output_volume_percent"],
                state["audio_input_enabled"],
                state["display_dimming_percent"],
                state["display_power_on"],
            )
            if controls != applied_controls:
                _apply(state)
                applied_controls = controls
                print(
                    "applied Venus hardware controls at state revision "
                    f"{state['revision']}",
                    flush=True,
                )
        except Exception as exc:
            print(f"kai-hardware-map: {exc}", file=sys.stderr, flush=True)
        time.sleep(interval)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"kai-hardware-map: {exc}") from exc
