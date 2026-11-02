#!/usr/bin/env python3
"""Local macro/event bridge for Venus peripherals and Kai's signed trigger API."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def _profile() -> None:
    path = Path(
        os.environ.get("KAI_PERIPHERAL_ENV", "~/.config/kai/peripherals.env")
    ).expanduser()
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _run(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "command failed").strip())
    return result.stdout.strip()


def _audio(mute: bool, node: str = "@DEFAULT_AUDIO_SINK@") -> None:
    _run("wpctl", "set-mute", node, "1" if mute else "0")


def _volume(level: int, node: str = "@DEFAULT_AUDIO_SINK@") -> None:
    if not 0 <= level <= 100:
        raise ValueError("volume level must be between 0 and 100")
    _run("wpctl", "set-volume", node, f"{level}%")


def _audio_toggle(node: str = "@DEFAULT_AUDIO_SINK@") -> bool:
    status = _run("wpctl", "get-volume", node)
    muted = "[MUTED]" in status.upper()
    return muted


def _display(level: int) -> None:
    failures = []
    try:
        _run("brightnessctl", "--class=backlight", "set", f"{level}%")
        return
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        failures.append(str(exc))
    try:
        _run("ddcutil", "setvcp", "10", str(level), "--noverify")
        return
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        failures.append(str(exc))
    raise RuntimeError("could not set display brightness: " + "; ".join(failures))


def _display_power(enabled: bool) -> None:
    """Control the configured local display without granting backend access."""
    output = os.environ.get("KAI_DISPLAY_OUTPUT", "").strip()
    backend = os.environ.get("KAI_DISPLAY_BACKEND", "auto").strip().lower()
    failures = []
    if backend in ("auto", "wayland") and output:
        try:
            _run("wlr-randr", "--output", output, "--on" if enabled else "--off")
            return
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            failures.append(str(exc))
            if backend == "wayland":
                raise RuntimeError(
                    "could not change Wayland display power: " + "; ".join(failures)
                ) from exc
    if backend in ("auto", "x11"):
        try:
            _run("xset", "dpms", "force", "on" if enabled else "off")
            return
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            failures.append(str(exc))
    raise RuntimeError("could not change display power: " + "; ".join(failures))


def _send(payload: dict[str, object]) -> dict:
    endpoint = os.environ.get(
        "KAI_TRIGGER_URL", "http://100.68.170.10:8765/device/trigger"
    )
    secret = os.environ.get("KAI_DEVICE_WEBHOOK_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError(
            "KAI_DEVICE_WEBHOOK_SECRET must be set to a 32+ character key"
        )
    token = os.environ.get("KAI_AUTH_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError(
            "KAI_AUTH_TOKEN must be set in the protected peripheral profile"
        )
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    timestamp = str(int(time.time()))
    nonce = secrets.token_urlsafe(24)
    signature = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode() + b"." + nonce.encode() + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    request = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            "X-Kai-Timestamp": timestamp,
            "X-Kai-Nonce": nonce,
            "X-Kai-Signature": signature,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode("utf-8", "replace")
        raise RuntimeError(f"trigger endpoint returned {exc.code}: {detail}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    audio = commands.add_parser(
        "audio", help="mute, unmute, or toggle the default speaker"
    )
    audio.add_argument("state", choices=("mute", "unmute", "toggle"))
    mic = commands.add_parser(
        "mic", help="mute, unmute, or toggle the default microphone"
    )
    mic.add_argument("state", choices=("mute", "unmute", "toggle"))
    display = commands.add_parser(
        "dim", help="set display brightness from 0 to 100 percent"
    )
    display.add_argument("level", type=int)
    volume = commands.add_parser(
        "volume", help="set default speaker volume from 0 to 100 percent"
    )
    volume.add_argument("level", type=int)
    power = commands.add_parser(
        "display-power", help="turn the companion display on or off"
    )
    power.add_argument("state", choices=("on", "off"))
    camera = commands.add_parser("camera", help="toggle live camera observation")
    camera.add_argument("state", choices=("on", "off"))
    commands.add_parser("memory-dump", help="request a manual memory consolidation")
    args = parser.parse_args()

    try:
        _profile()
        if args.action == "audio":
            enabled = (
                _audio_toggle() if args.state == "toggle" else args.state == "unmute"
            )
            _audio(not enabled)
            payload = {"command": "audio_output", "enabled": enabled}
        elif args.action == "mic":
            enabled = (
                _audio_toggle("@DEFAULT_AUDIO_SOURCE@")
                if args.state == "toggle"
                else args.state == "unmute"
            )
            _audio(not enabled, "@DEFAULT_AUDIO_SOURCE@")
            payload = {"command": "audio_input", "enabled": enabled}
        elif args.action == "dim":
            if not 0 <= args.level <= 100:
                raise RuntimeError("brightness level must be between 0 and 100")
            _display(args.level)
            payload = {"command": "display_dimming", "level": args.level}
        elif args.action == "volume":
            _volume(args.level)
            payload = {"command": "audio_output_volume", "level": args.level}
        elif args.action == "display-power":
            enabled = args.state == "on"
            _display_power(enabled)
            payload = {"command": "display_power", "enabled": enabled}
        elif args.action == "camera":
            payload = {"command": "camera_observation", "enabled": args.state == "on"}
        else:
            payload = {"command": "memory_dump"}
        print(json.dumps(_send(payload), ensure_ascii=False))
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"kai-peripheral: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
