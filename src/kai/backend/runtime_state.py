"""Small atomic snapshot for device controls across an orderly restart.

Chat turns and memory remain authoritative in SQLite. This file only restores
the peripheral profile and the last device presentation state.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kai.backend.device import EMOTIONS, DeviceState

STATE_VERSION = 1


def load_device_state(path: Path) -> DeviceState:
    """Restore the last safe state; malformed/old snapshots start cleanly."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return DeviceState()
        if payload.get("version") != STATE_VERSION:
            return DeviceState()
        values = payload.get("device")
        if not isinstance(values, dict):
            return DeviceState()
        # Restore durable presentation/peripheral preferences only. Gaze,
        # motions, canvas revisions, and active activity are process-local.
        fields: dict[str, Any] = {}
        if values.get("emotion") in EMOTIONS:
            fields["emotion"] = values["emotion"]
        for name in ("audio_input_enabled", "audio_output_enabled", "display_power_on"):
            if type(values.get(name)) is bool:
                fields[name] = values[name]
        for name in ("display_dimming_percent", "audio_output_volume_percent"):
            value = values.get(name)
            if type(value) is int and 0 <= value <= 100:
                fields[name] = value
        persona = values.get("persona")
        if isinstance(persona, str) and persona:
            fields["persona"] = persona
        return DeviceState(**fields)
    except (OSError, ValueError, TypeError):
        return DeviceState()


def save_runtime_state(
    path: Path,
    device: DeviceState,
    consolidation: dict[str, Any],
    *,
    last_activity: str | None = None,
) -> None:
    """Write and fsync a private snapshot, then atomically replace the old one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": STATE_VERSION,
        "saved_at": datetime.now(UTC).isoformat(),
        "device": asdict(device),
        "memory_worker": consolidation,
        "conversation_last_activity": last_activity,
    }
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = stream.name
            os.chmod(temporary, 0o600)
            json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
        try:
            os.chmod(path, 0o600)
            descriptor = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        except OSError:
            # Filesystems that do not support directory fsync still have the
            # atomic replace and the fsynced file contents.
            pass
    finally:
        if temporary is not None:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
