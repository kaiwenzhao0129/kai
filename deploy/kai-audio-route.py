#!/usr/bin/env python3
"""Select configured PipeWire defaults by node-name fragment.

Preserve defaults otherwise.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path


def load_profile() -> None:
    path = Path(os.environ.get("KAI_KIOSK_ENV", "~/kai/kiosk.env")).expanduser()
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def find_node(status: str, section: str, selector: str) -> str | None:
    current = ""
    wanted = section.lower()
    for line in status.splitlines():
        if re.search(r"\bSinks:\s*$", line):
            current = "sink"
            continue
        if re.search(r"\bSources:\s*$", line):
            current = "source"
            continue
        if re.search(r"\bFilters:\s*$", line):
            current = ""
        if current != wanted:
            continue
        match = re.match(r"\s*\*?\s*(\d+)\.\s+(.+?)(?:\s+\[.*)?$", line)
        if match and selector.casefold() in match.group(2).casefold():
            return match.group(1)
    return None


def main() -> int:
    load_profile()
    selectors = {
        "source": os.environ.get("KAI_AUDIO_SOURCE_MATCH", "").strip(),
        "sink": os.environ.get("KAI_AUDIO_SINK_MATCH", "").strip(),
    }
    if not any(selectors.values()):
        print("Kai audio: using current PipeWire defaults (selectors are unset)")
        return 0
    try:
        status = subprocess.run(
            ["wpctl", "status", "-n"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout
        for kind, selector in selectors.items():
            if not selector:
                continue
            node = find_node(status, kind, selector)
            if node is None:
                raise RuntimeError(f"no PipeWire {kind} matches {selector!r}")
            subprocess.run(["wpctl", "set-default", node], timeout=5, check=True)
            print(f"Kai audio: default {kind} set to node {node} ({selector})")
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        print(f"kai-audio-route: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
