#!/usr/bin/env python3
"""Validate PR #218 camera gating and Venus↔Gaming PC network configuration.

Run on Venus: ``python3 deploy/validate-camera-workload.py``. Reads the
repository ``.env`` (or ``--env PATH``), makes read-only HTTP/TCP checks, and
prints no environment values other than non-secret URLs/IPs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def read_env(path: Path) -> dict[str, str]:
    values = dict(os.environ)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values.setdefault(key.strip(), value.strip().strip("'\""))
    return values


def check(label: str, ok: bool, detail: str, *, warning: bool = False) -> bool:
    status = "PASS" if ok else "WARN" if warning else "FAIL"
    print(f"[{status}] {label}: {detail}")
    return ok or warning


def get_json(url: str, timeout: float = 3.0) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        value = json.loads(response.read().decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("response is not a JSON object")
    return value


def retry(operation, *, attempts: int, delay: float):
    """Retry a read-only probe with bounded exponential backoff."""
    last_error = None
    for attempt in range(attempts):
        try:
            return operation(), attempt
        except (OSError, ValueError, urllib.error.URLError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(delay * (2**attempt))
    raise last_error  # type: ignore[misc]


def fallback_urls(url: str, direct_host: str, tailnet_host: str) -> list[str]:
    """Try the configured URL, then its Tailscale equivalent after link loss."""
    candidates = [url]
    if not direct_host or not tailnet_host:
        return candidates
    parts = urlsplit(url)
    if parts.hostname != direct_host:
        return candidates
    netloc = tailnet_host
    if parts.port:
        netloc += f":{parts.port}"
    candidates.append(urlunsplit(parts._replace(netloc=netloc)))
    return candidates


def request_json_with_fallback(
    url: str,
    *,
    direct_host: str,
    tailnet_host: str,
    attempts: int,
    delay: float,
) -> tuple[dict, int, str]:
    last_error = None
    urls = fallback_urls(url, direct_host, tailnet_host)
    for index, candidate in enumerate(urls):
        try:
            value, attempts_used = retry(
                lambda candidate=candidate: get_json(candidate),
                attempts=attempts,
                delay=delay,
            )
            return value, attempts_used, candidate
        except (OSError, ValueError, urllib.error.URLError) as exc:
            last_error = exc
            if index + 1 < len(urls):
                print("[WARN] direct endpoint unavailable; trying Tailscale fallback")
    raise last_error  # type: ignore[misc]


def vision_node_aligned(
    raw: str, vision_url: str, *, deep_enabled: bool = False
) -> bool:
    """Require the explicitly scoped Ollama satellite, without probing it."""
    gaming = []
    seen = set()
    for entry in raw.split(","):
        if not entry.strip():
            continue
        match = re.fullmatch(
            r"\s*([^=\[\],]+?)\s*(?:\[([^\[\]]+)\])?\s*=\s*([^@]+)@(.+)", entry
        )
        if not match:
            return False
        name = match.group(1).strip()
        role = (match.group(2) or "").strip().lower()
        if not name or name in seen or role not in ("", "vision-only", "vision-deep"):
            return False
        seen.add(name)
        if name == "gaming-pc":
            gaming.append(
                (
                    role,
                    match.group(3).strip(),
                    match.group(4).strip().rstrip("/"),
                )
            )
    return bool(vision_url) and gaming == [
        (
            "vision-deep" if deep_enabled else "vision-only",
            "ollama",
            vision_url.rstrip("/"),
        )
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", type=Path, default=Path(".env"))
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--retry-delay", type=float, default=1.0)
    args = parser.parse_args()
    if args.retries < 1 or args.retry_delay < 0:
        parser.error("--retries must be >= 1 and --retry-delay must be >= 0")
    env = read_env(args.env)
    failures = 0

    enabled = env.get("KAI_CAMERA_LIVE_ENABLED", "false").lower() == "true"
    failures += not check(
        "live camera opt-in",
        enabled,
        "KAI_CAMERA_LIVE_ENABLED must be true to activate the PR #218 observer",
    )
    try:
        interval = int(env.get("KAI_CAMERA_INTERVAL_S", "60"))
        valid_interval = interval >= 30
    except ValueError:
        interval, valid_interval = 0, False
    failures += not check(
        "observation interval",
        valid_interval,
        f"{interval}s (minimum 30s)",
    )

    workload_url = env.get("KAI_CAMERA_WORKLOAD_URL", "").rstrip("/")
    vision_url = env.get("KAI_VISION_BASE_URL", "").rstrip("/")
    model = env.get("KAI_VISION_MODEL", "").strip()
    direct_host = env.get("KAI_GAMING_PC_DIRECT_HOST", "10.10.10.2").strip()
    tailnet_host = (
        env.get("KAI_GAMING_PC_TAILSCALE_HOST", "").strip() or "100.114.70.81"
    )
    deep_enabled = env.get("KAI_DEEP_THINK_ENABLED", "false").lower() == "true"
    node_match = vision_node_aligned(
        env.get("KAI_NODES", ""), vision_url, deep_enabled=deep_enabled
    )
    role_label = "vision-deep" if deep_enabled else "vision-only"
    failures += not check(
        "Gaming PC node alignment",
        node_match,
        (
            f"gaming-pc[{role_label}] matches KAI_VISION_BASE_URL"
            if node_match
            else "set the Gaming PC scoped role to the same URL as KAI_VISION_BASE_URL"
        ),
    )
    configured = bool(workload_url and vision_url and model)
    failures += not check(
        "camera gate configuration",
        configured,
        (
            "workload URL, remote vision URL, and vision model are present"
            if configured
            else "set KAI_CAMERA_WORKLOAD_URL, KAI_VISION_BASE_URL, "
            "and KAI_VISION_MODEL"
        ),
    )

    if workload_url:
        try:
            status, attempts_used, used_url = request_json_with_fallback(
                workload_url,
                direct_host=direct_host,
                tailnet_host=tailnet_host,
                attempts=args.retries,
                delay=args.retry_delay,
            )
            if used_url != workload_url:
                print("[INFO] PC workload gate reached over Tailscale fallback")
            if attempts_used:
                print(
                    f"[INFO] PC workload gate recovered after {attempts_used} retry(s)"
                )
            idle = status.get("busy") is False
            check(
                "PC workload gate",
                idle,
                "PC reports idle"
                if idle
                else f"PC reports busy/unknown ({status.get('app', 'unknown')})",
                warning=not idle,
            )
        except (OSError, ValueError, urllib.error.URLError) as exc:
            check(
                "PC workload gate",
                False,
                f"status endpoint unavailable: {exc}",
                warning=True,
            )
    else:
        check(
            "PC workload gate", False, "no workload status URL configured", warning=True
        )

    if vision_url:
        try:
            tags, attempts_used, used_url = request_json_with_fallback(
                f"{vision_url}/api/tags",
                direct_host=direct_host,
                tailnet_host=tailnet_host,
                attempts=args.retries,
                delay=args.retry_delay,
            )
            if used_url != f"{vision_url}/api/tags":
                print("[INFO] Gaming PC Ollama reached over Tailscale fallback")
            if attempts_used:
                print(
                    f"[INFO] Gaming PC Ollama recovered after {attempts_used} retry(s)"
                )
            names = {
                str(item.get("name", ""))
                for item in tags.get("models", [])
                if isinstance(item, dict)
            }
            present = bool(model and model in names)
            check(
                "Gaming PC Ollama",
                present,
                f"{model} is available"
                if present
                else f"{model or 'vision model'} missing from /api/tags",
                warning=not present,
            )
        except (OSError, ValueError, urllib.error.URLError) as exc:
            check("Gaming PC Ollama", False, f"{exc}", warning=True)

    # Direct 2.5 GbE status is independent of Tailscale reachability.
    host = direct_host
    try:
        route = subprocess.run(
            ["ip", "-o", "route", "get", host],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        ).stdout.strip()
        dev_match = re.search(r"\bdev\s+(\S+)", route)
        dev = dev_match.group(1) if dev_match else ""
        connected = False
        if dev:

            def direct_connection() -> bool:
                with socket.create_connection((host, 11434), timeout=2):
                    return True

            try:
                _, attempts_used = retry(
                    direct_connection,
                    attempts=args.retries,
                    delay=args.retry_delay,
                )
                connected = True
                if attempts_used:
                    print(
                        "[INFO] direct Ethernet probe recovered after "
                        f"{attempts_used} retry(s)"
                    )
            except (OSError, ValueError, urllib.error.URLError):
                connected = False
        speed_path = Path("/sys/class/net") / dev / "speed"
        speed = int(speed_path.read_text().strip()) if speed_path.exists() else -1
        try:
            minimum = int(env.get("KAI_GAMING_PC_LINK_MIN_MBPS", "2500"))
        except ValueError:
            minimum = 2500
        fast = speed >= minimum
        check(
            "direct 2.5 GbE path",
            connected and fast,
            f"{host} via {dev or 'unknown interface'}, link {speed} Mbps, "
            f"TCP/11434 {'open' if connected else 'closed'}; "
            f"expected >= {minimum} Mbps",
            warning=True,
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        check(
            "direct 2.5 GbE path",
            False,
            f"route/link check unavailable: {exc}",
            warning=True,
        )

    print("\nCamera gate readiness: " + ("READY" if failures == 0 else "NOT READY"))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
