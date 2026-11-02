"""Phase 11: synthetic microphone capture and signed hardware macro checks."""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import struct
import time
import wave
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_deploy_module(filename: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "deploy" / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_diagnostic_accepts_mock_microphone_stream(tmp_path):
    diagnostic = _load_deploy_module("test_audio_pipeline.py", "kai_audio_diagnostic")
    sample = tmp_path / "mock-mic.wav"
    with wave.open(str(sample), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(48000)
        stream.writeframes(b"".join(struct.pack("<h", 900) for _ in range(4800)))
    result = diagnostic.validate_capture(sample)
    assert result["duration_s"] == pytest.approx(0.1)
    assert result["rms"] == pytest.approx(900)


def test_peripheral_bridge_maps_allowlisted_hardware_commands(monkeypatch):
    bridge = _load_deploy_module("kai-peripheral-trigger.py", "kai_peripheral_trigger")
    calls = []
    monkeypatch.setattr(bridge, "_run", lambda *args: calls.append(args) or "")
    monkeypatch.setenv("KAI_DISPLAY_BACKEND", "x11")
    bridge._volume(36)
    bridge._display_power(False)
    assert calls == [
        ("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "36%"),
        ("xset", "dpms", "force", "off"),
    ]
    with pytest.raises(ValueError):
        bridge._volume(101)


def test_hardware_mapper_applies_signed_device_state_to_host_controls(monkeypatch):
    mapper = _load_deploy_module("kai-hardware-map.py", "kai_hardware_map")
    calls = []
    monkeypatch.setattr(mapper, "_run", lambda *args: calls.append(args) or "")
    monkeypatch.setenv("KAI_DISPLAY_BACKEND", "x11")
    mapper._apply(
        {
            "audio_output_enabled": False,
            "audio_output_volume_percent": 28,
            "audio_input_enabled": True,
            "display_dimming_percent": 44,
            "display_power_on": False,
        }
    )
    assert calls == [
        ("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"),
        ("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "28%"),
        ("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "0"),
        ("brightnessctl", "--class=backlight", "set", "44%"),
        ("xset", "dpms", "force", "off"),
    ]


def _signed_headers(secret: str, body: bytes) -> dict[str, str]:
    timestamp = str(int(time.time()))
    nonce = "phase11-" + str(time.time_ns())
    signature = hmac.new(
        secret.encode(),
        timestamp.encode() + b"." + nonce.encode() + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Kai-Timestamp": timestamp,
        "X-Kai-Nonce": nonce,
        "X-Kai-Signature": signature,
    }


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {"command": "audio_output_volume", "level": 37},
            "audio_output_volume_percent",
        ),
        ({"command": "display_dimming", "level": 42}, "display_dimming_percent"),
        ({"command": "display_power", "enabled": False}, "display_power_on"),
        ({"command": "audio_input", "enabled": False}, "audio_input_enabled"),
    ],
)
def test_signed_macro_updates_validated_hardware_state(
    client, monkeypatch, payload, expected
):
    from kai.backend.routes import device as device_routes

    # TestClient's synthetic peer name is not an IP. Keep this focused on HMAC
    # verification and command validation while the production route still
    # applies its private/loopback/Tailscale source check.
    monkeypatch.setattr(device_routes, "_local_request", lambda _request: True)
    secret = "phase11-test-secret-" + ("x" * 32)
    client.app.state.config = replace(
        client.app.state.config,
        backend=replace(client.app.state.config.backend, device_webhook_secret=secret),
    )
    body = json.dumps(payload, separators=(",", ":")).encode()
    response = client.post(
        "/device/trigger", content=body, headers=_signed_headers(secret, body)
    )
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] is True
    assert client.get("/device").json()[expected] == payload.get(
        "level", payload.get("enabled")
    )


def test_signed_macro_refuses_unsigned_or_out_of_range_controls(client, monkeypatch):
    from kai.backend.routes import device as device_routes

    monkeypatch.setattr(device_routes, "_local_request", lambda _request: True)
    secret = "phase11-test-secret-" + ("x" * 32)
    client.app.state.config = replace(
        client.app.state.config,
        backend=replace(client.app.state.config.backend, device_webhook_secret=secret),
    )
    response = client.post(
        "/device/trigger",
        json={
            "command": "audio_output_volume",
            "level": 140,
        },
    )
    assert response.status_code == 401

    body = b'{"command":"audio_output_volume","level":140}'
    response = client.post(
        "/device/trigger", content=body, headers=_signed_headers(secret, body)
    )
    assert response.status_code == 422
