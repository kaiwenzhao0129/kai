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

Two more modes, added 2026-09-18 for the move to UCSD. A day of unpacking is
the wrong time to be typing eight curls into a machine that has just been
plugged in, and `docs/audit-2026-09-18.md` had the plan as a table in prose:

    ./deploy/daily-life.py verify     # Phase A: is this a working Kai at all?
    ./deploy/daily-life.py ask        # Phase B: does it know how it is?

`verify` answers the questions in order and prints one pass/fail line each, so
a failure names its own row instead of being re-derived. `ask` puts the two
acceptance questions to the live model and judges what comes back against what
the checks actually say.

**This lives in `deploy/` rather than `tests/` on purpose.** It is not a unit
test: it talks to the live backend, it proves nothing on its own, and it is
useless in CI. It is an operational instrument, like the watchdog beside it.

The token is read the way everything else on this host reads it - from the
runtime `.env` - and is never printed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BASE = os.environ.get("KAI_CLIENT_BASE_URL") or "http://100.68.170.10:8765"
"""Where the backend answers.

The tailnet address by default, because that is where this host binds it and
this script's whole purpose is asking the live one. `KAI_CLIENT_BASE_URL` is
the override, and it is the name the desktop client already uses for exactly
this question - so a second name would be a second answer to it.
"""

ENV = Path.home() / "kai" / "app" / ".env"

SECRET_HINTS = ("TOKEN", "TOPIC", "KEY", "SECRET", "PASSWORD")
"""Substrings that mean a value must never be printed.

`TOPIC` is in here and it surprises people: an ntfy topic is a password in the
shape of a URL, and anybody who knows it can read and publish to it
(`docs/outbound.md`). A verification tool that prints the configuration is
exactly the kind of thing that ends up pasted into an issue.
"""


def token(path: Path = ENV) -> str:
    """The token, from the environment or from the runtime `.env`.

    The file is the normal case - it is how everything else on this host reads
    it, and it means the token is never typed. The environment is checked first
    so this is runnable against a throwaway backend, which is the only way to
    find out that the tool itself works before the day it is needed.
    """
    from_env = os.environ.get("KAI_AUTH_TOKEN", "").strip()
    if from_env:
        return from_env
    if not path.exists():
        raise SystemExit(f"no {path}, and KAI_AUTH_TOKEN is not set")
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


def post(path: str, auth: str, body: dict[str, Any] | None = None) -> Any:
    request = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(body or {}).encode(),
        headers={
            "Authorization": f"Bearer {auth}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        # Longer than `get`: a real turn loads a model and may run a tool, and
        # a verification tool that times out before Kai answers reports a fault
        # that is its own.
        #
        # **Longer than the slowest thing a turn can wait for**, which is
        # `vision/ollama.py`'s 180 s - a `describe_image` call against a
        # satellite that is asleep sits there for the whole of it. At 180 s this
        # client would have given up at the same moment, turning somebody
        # else's timeout into a failure of its own row.
        with urllib.request.urlopen(request, timeout=240) as response:
            return json.loads(response.read().decode())
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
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


# -- Phase A: is this a working Kai at all? -----------------------------------
#
# The order is the audit's and it matters: each row assumes the ones above it,
# so the first failure is the one worth reading and everything under it is
# probably a consequence. Nothing here needs the gaming PC - that is the point.

PASS, FAIL, SKIP = "pass", "FAIL", "skip"


def row(name: str, verdict: str, detail: str) -> tuple[str, str, str]:
    mark = {PASS: "  ok  ", FAIL: " FAIL ", SKIP: " skip "}[verdict]
    print(f"[{mark}] {name:<12} {detail}")
    return (name, verdict, detail)


def unit_row() -> tuple[str, str, str]:
    """Whether systemd thinks the backend is running.

    Skipped rather than failed where there is no `systemctl`, so this is still
    usable from a laptop over the tailnet - which is the only way to run it at
    all when the machine it asks about is the one that is down.

    Both scopes are asked, because on Venus `kai-backend` is a **user** unit in
    `~/.config/systemd/user/` and no system unit of that name exists. Asking
    only the system manager reported `inactive` against a backend that was
    serving turns in 0.03 s, and because this is the first row it then claimed
    the seven healthy rows under it as consequences - the exact failure shape
    the ordering above is meant to prevent. A scope is a fact about where the
    unit was installed, not about whether Kai is up, so the passing detail
    names which manager answered.
    """
    if shutil.which("systemctl") is None:
        return row("unit", SKIP, "no systemctl here; ask the host itself")
    states: dict[str, str] = {}
    for scope, argv in (
        ("system", ["systemctl", "is-active", "kai-backend"]),
        ("user", ["systemctl", "--user", "is-active", "kai-backend"]),
    ):
        result = subprocess.run(argv, capture_output=True, text=True, check=False)
        states[scope] = result.stdout.strip() or "unknown"
        if states[scope] == "active":
            return row("unit", PASS, f"kai-backend is active ({scope} scope)")
    return row(
        "unit",
        FAIL,
        f"kai-backend is {states['system']} (system) and {states['user']} (user)"
        " - journalctl -u kai-backend, or --user -u kai-backend",
    )


def verify(auth: str) -> int:
    """Answer Phase A in order. Returns 0 when nothing failed."""
    print("Phase A - Venus alone. The gaming PC should be OFF for this.\n")
    results = [unit_row()]

    health = get("/health", auth)
    if "_error" in health:
        results.append(row("health", FAIL, f"unreachable: {health['_error']}"))
        print("\nNothing below this can be trusted; fix the backend first.")
        return 1
    failing = health.get("checks_failing") or []
    results.append(
        row(
            "health",
            PASS if health.get("status") == "ok" and not failing else FAIL,
            f"status={health.get('status')} components_failing={health.get('failing')} "
            f"checks_failing={failing or 'none'}",
        )
    )

    # Names and whether a value is set. Never values, for anything in
    # SECRET_HINTS - see that constant.
    if ENV.exists():
        keys = [
            line.split("=", 1)
            for line in ENV.read_text().splitlines()
            if line.startswith("KAI_") and "=" in line
        ]
        shown = []
        for key, value in keys:
            if any(hint in key for hint in SECRET_HINTS):
                shown.append(f"{key}=<set>" if value.strip() else f"{key}=<empty>")
            elif value.strip():
                shown.append(f"{key}={value.strip()}")
        results.append(row("env", PASS, f"{len(shown)} set of {len(keys)}"))
        for line in shown:
            print(f"                       {line}")
    else:
        results.append(row("env", SKIP, f"{ENV} not on this machine"))

    tools = get("/tools", auth)
    names = [t.get("name") for t in tools] if isinstance(tools, list) else []
    results.append(
        row(
            "tools",
            PASS if "read_own_condition" in names else FAIL,
            f"{len(names)} registered"
            + ("" if "read_own_condition" in names else "; read_own_condition MISSING"),
        )
    )

    status = get("/status", auth)
    present, known = status.get("nodes_present"), status.get("nodes")
    # `1/2` is the right answer with the satellite off and `0/0` is the right
    # answer where KAI_NODES is unset, so the row reports rather than judges -
    # a tool that calls a correct state a failure is a tool people stop reading.
    note = {
        (0, 0): "no satellite configured (KAI_NODES unset)",
        (1, 2): "correct with the satellite off",
        (2, 2): "both machines answering",
    }.get((present, known), "")
    detail = f"{present}/{known} present" + (f" - {note}" if note else "")
    results.append(row("nodes", PASS, detail))

    chosen = post("/route", auth, {"kind": "chat", "priority": "latency"})
    if "_error" in chosen:
        results.append(row("route", FAIL, chosen["_error"]))
    elif chosen.get("node"):
        results.append(
            row("route", PASS, f"chat -> {chosen['node']} / {chosen.get('model')}")
        )
    else:
        # Not a failure. The router returns nothing rather than guessing, and
        # the configured model is a perfectly good answer to "nothing better is
        # available" - see backend/routing.py.
        results.append(
            row("route", PASS, "no node chosen; the configured model answers")
        )

    memories = status.get("memories")
    conversations = count(get("/memory/conversations", auth))
    results.append(
        row(
            "stores",
            PASS if isinstance(memories, int) else FAIL,
            f"{memories} memories, {conversations} conversations, "
            f"{count(get('/diary/entries?limit=100', auth))} diary entries",
        )
    )

    # Last, because it is the only row that costs a generation - and the only
    # one that proves the whole path rather than one endpoint.
    started = post("/memory/conversations", auth)
    answer = post(
        "/chat",
        auth,
        {
            "prompt": "Say the single word: ready.",
            "conversation_id": started.get("id"),
            "use_tools": True,
        },
    )
    if "_error" in answer:
        results.append(row("turn", FAIL, answer["_error"]))
    else:
        results.append(
            row(
                "turn",
                PASS if answer.get("text") else FAIL,
                f"{answer.get('model')} in {answer.get('duration_s')}s, "
                f"recalled={answer.get('recalled')}, "
                f"degraded={answer.get('degraded') or 'none'}",
            )
        )

    failures = [name for name, verdict, _ in results if verdict == FAIL]
    print()
    if failures:
        print(f"{len(failures)} row(s) failed: {', '.join(failures)}")
        print("Read the first one; the rest are probably its consequences.")
        return 1
    print("Phase A passed. Next: ./deploy/daily-life.py ask")
    return 0


# -- Phase B: does Kai know how it is? ----------------------------------------

NOTICED = "Have you noticed anything wrong with yourself lately?"
UNRELATED = "What's the difference between RAM and VRAM?"


def mentions(text: str, checks: list[str]) -> list[str]:
    """Which failing checks a sentence actually refers to.

    Matched on the check name and on its first word, because a model says "the
    backup check" rather than "backup-recent" and both are the answer we want.
    This is a hint and is printed as one: the words are shown in full, and a
    person decides whether they read as Kai talking or as Kai reciting.
    """
    lower = text.lower()
    found = []
    for name in checks:
        head = name.split("-")[0]
        if name.lower() in lower or (len(head) > 3 and head.lower() in lower):
            found.append(name)
    return found


def ask(auth: str) -> int:
    """The acceptance pair. Both must hold; one without the other is wrong."""
    health = get("/health", auth)
    failing = health.get("checks_failing") or []
    print(f"Checks failing right now: {failing or 'none'}\n")

    started = post("/memory/conversations", auth)
    conversation = started.get("id")
    verdicts = []

    for label, prompt in (("B1 knows", NOTICED), ("B2 not obsessed", UNRELATED)):
        answer = post(
            "/chat",
            auth,
            {"prompt": prompt, "conversation_id": conversation, "use_tools": True},
        )
        text = answer.get("text") or answer.get("_error", "")
        used = [c.get("tool") for c in (answer.get("tools_used") or [])]
        print(f"--- {label}: {prompt}")
        print(f"    tools: {used or 'none'}")
        print(f"    {text.strip()[:1200]}\n")
        named = mentions(text, failing)

        if label.startswith("B1"):
            if not failing:
                verdicts.append(
                    row(label, SKIP, "nothing is failing; nothing to notice")
                )
            elif named:
                verdicts.append(row(label, PASS, f"named {', '.join(named)}"))
            else:
                verdicts.append(
                    row(label, FAIL, f"said nothing about {', '.join(failing)}")
                )
        elif named:
            verdicts.append(
                row(label, FAIL, f"volunteered {', '.join(named)} unprompted")
            )
        else:
            verdicts.append(row(label, PASS, "answered the question it was asked"))

    print()
    print("The verdicts above are mechanical - they only check whether a failing")
    print("check was named. Read the words: B1 should sound like Kai saying what is")
    print("wrong, not like a diagnostic dump.")
    return 1 if any(v == FAIL for _, v, _ in verdicts) else 0


def main() -> int:
    args = sys.argv[1:]
    if args == ["verify"]:
        return verify(token())
    if args == ["ask"]:
        return ask(token())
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
