#!/usr/bin/env python3
"""Snapshot what a day of living with Kai actually moved.

`specs/phase-5.md` step 8 says the test is not `pytest` - it is living with the
thing for a day. That needs evidence rather than impressions, and impressions
are what you get when the only record is your memory of how it felt.

So: take a snapshot before, use Kai normally, take another after, and diff them.
Every number here is read from the running system.

    ./deploy/daily-life.py snapshot before.json
    ...live with it...
    ./deploy/daily-life.py snapshot after.json
    ./deploy/daily-life.py diff before.json after.json

**This lives in `deploy/` rather than `tests/` on purpose.** It is not a unit
test: it talks to the live backend, it proves nothing on its own, and it is
useless in CI. It is an operational instrument, like the watchdog beside it.

The token is read the way everything else on this host reads it - from the
runtime `.env` - and is never printed.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BASE = "http://100.68.170.10:8765"
ENV = Path.home() / "kai" / "app" / ".env"


def token(path: Path = ENV) -> str:
    for line in path.read_text().splitlines():
        if line.startswith("KAI_AUTH_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(f"no KAI_AUTH_TOKEN in {path}")


def get(path: str, auth: str) -> Any:
    request = urllib.request.Request(
        f"{BASE}{path}", headers={"Authorization": f"Bearer {auth}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode())
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        # A missing endpoint is data, not a crash: this script is also how you
        # find out that something stopped answering.
        return {"_error": str(exc)}


def count(value: Any) -> int:
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict):
        for key in ("memories", "conversations", "entries", "results"):
            if isinstance(value.get(key), list):
                return len(value[key])
    return -1


def snapshot(auth: str) -> dict[str, Any]:
    status = get("/status", auth)
    personality = get("/personality", auth)
    device = get("/device", auth)
    observed = get("/memory/observed", auth)
    conversations = get("/memory/conversations", auth)

    return {
        # -- does Kai remember today? --------------------------------------
        "memories": status.get("memories"),
        "unconfirmed": count(observed),
        "candidates": count(get("/memory/candidates", auth)),
        "conversations": count(conversations),
        "turns": sum(
            c.get("turn_count") or 0
            for c in (conversations if isinstance(conversations, list) else [])
        ),
        "diary_entries": count(get("/diary/entries?limit=100", auth)),
        # -- is Kai someone? -----------------------------------------------
        "traits": (personality.get("layers") or {}).get("character", {}),
        "mood": ((personality.get("layers") or {}).get("dynamic") or {}).get("mood"),
        "acting_traits": personality.get("acting_traits"),
        # -- is the companion following along? -----------------------------
        "device": {k: device.get(k) for k in ("activity", "emotion", "revision")},
        # -- is the machine honest about itself? ---------------------------
        "nodes_present": status.get("nodes_present"),
        "nodes": status.get("nodes"),
        "checks_failing": status.get("checks_failing"),
        "critique": [c.get("subject") for c in get("/observability/critique", auth)]
        if isinstance(get("/observability/critique", auth), list)
        else [],
        # -- the evidence itself, not just its count -----------------------
        "unconfirmed_detail": [
            {
                "kind": m.get("kind"),
                "evidence": m.get("evidence"),
                "content": m.get("content"),
            }
            for m in (observed if isinstance(observed, list) else [])
        ],
    }


def diff(before: dict[str, Any], after: dict[str, Any]) -> int:
    """Print what moved. Returns 0 if anything did, 1 if the day left no trace."""
    moved = 0
    print(f"{'':<18} {'before':>26}   {'after':>26}")
    print("-" * 74)
    for key in before:
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        moved += 1
        if key == "unconfirmed_detail":
            print("\nnew evidence:")
            # `or []` because an older snapshot may predate a field. A tool for
            # inspecting a broken system must not be the second thing to break.
            known = {json.dumps(m, sort_keys=True) for m in (old or [])}
            for m in new or []:
                if json.dumps(m, sort_keys=True) not in known:
                    body = str(m["content"])[:70]
                    print(f"  {m['kind']:<11} evidence={m['evidence']}  {body}")
            continue
        print(f"{key:<18} {str(old)[:26]:>26} → {str(new)[:26]:>26}")

    print()
    if not moved:
        print("Nothing moved. A day of use that leaves no trace is the finding,")
        print("not a failed measurement - see specs/phase-5.md step 3.")
        return 1
    print(f"{moved} thing{'' if moved == 1 else 's'} changed.")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["snapshot"] and len(args) == 2:
        state = snapshot(token())
        Path(args[1]).write_text(json.dumps(state, indent=2))
        print(f"wrote {args[1]}")
        for key in ("memories", "conversations", "turns", "unconfirmed", "candidates"):
            print(f"  {key:<15} {state[key]}")
        return 0
    if args[:1] == ["diff"] and len(args) == 3:
        return diff(
            json.loads(Path(args[1]).read_text()), json.loads(Path(args[2]).read_text())
        )
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
