"""Saved looks: one preset per outfit set.

The owner takes the hair bun off under SWAN and wants SWAN to come back that
way next time - on the web page and on the device alike, which is why presets
live here rather than in one browser's storage.

A preset is **opaque to the backend** beyond being a small JSON object. The page
decides what a look is made of (`avatar/wardrobe/presets.js` registers the
fields: colourway, pieces, her own hair and ears, accessories), so adding a
field later is a page change and nothing here moves.

One small file, written whole and atomically. A handful of sets, a few hundred
bytes each: a database would be ceremony.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, Final

from kai.logging import get_logger

log = get_logger(__name__)

SET_ID: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_BYTES: Final[int] = 16 * 1024
"""Per preset. A look is dozens of flags; anything bigger is not one."""


class PresetError(ValueError):
    """A preset that cannot be stored, with the reason."""


class WardrobePresets:
    """Presets by set id, kept in one JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._presets: dict[str, dict[str, Any]] = self._read()

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError):
            # A damaged file costs the saved looks, never the page.
            log.exception(
                "wardrobe presets at %s unreadable; starting empty", self.path
            )
            return {}
        return {k: v for k, v in raw.items() if SET_ID.match(k) and isinstance(v, dict)}

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._presets, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.path)

    def all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: dict(v) for k, v in self._presets.items()}

    def get(self, set_id: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._presets.get(set_id)
            return dict(found) if found is not None else None

    def save(self, set_id: str, preset: dict[str, Any]) -> dict[str, Any]:
        if not SET_ID.match(set_id or ""):
            raise PresetError(f"not a set id: {set_id!r}")
        if not isinstance(preset, dict):
            raise PresetError("a preset is a JSON object")
        if len(json.dumps(preset)) > MAX_BYTES:
            raise PresetError(f"a preset is at most {MAX_BYTES} bytes")
        with self._lock:
            self._presets[set_id] = preset
            self._write()
        log.info("saved the look for %s", set_id)
        return preset

    def delete(self, set_id: str) -> bool:
        with self._lock:
            if self._presets.pop(set_id, None) is None:
                return False
            self._write()
        return True
