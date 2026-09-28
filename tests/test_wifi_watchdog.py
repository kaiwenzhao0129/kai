"""The Wi-Fi watchdog's decision matrix.

Shell, tested like the Ollama watchdog: stub `ip`, `nmcli` and `logger` on
PATH and record what the script did. The fault it exists for - a rejoin that
keeps IPv6 and silently loses IPv4 - cost 23 minutes the first time and cannot
be reproduced on demand, so the decisions are pinned here instead.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "kai-wifi-watchdog.sh"

ROUTE = "default via 100.112.64.1 proto dhcp src 100.112.71.94 metric 600"


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def run(tmp_path):
    """Run the script once in a fake world; return what it did."""
    binaries = tmp_path / "bin"
    binaries.mkdir()
    state = tmp_path / "state"
    calls = tmp_path / "calls"

    def once(
        *,
        route: str = "",
        device_state: int = 100,
        now: int = 10_000,
        up_ok: bool = True,
    ) -> list[str]:
        calls.write_text("")
        _stub(binaries, "ip", f"echo '{route}'" if route else "exit 0")
        _stub(
            binaries,
            "nmcli",
            f'''echo "nmcli $*" >> "{calls}"
case "$*" in
  *"device show"*) echo "GENERAL.STATE:{device_state} (whatever)" ;;
  *"connection up"*) exit {0 if up_ok else 4} ;;
esac''',
        )
        _stub(binaries, "logger", f'echo "logger $*" >> "{calls}"')
        env = {
            **os.environ,
            "PATH": f"{binaries}:{os.environ['PATH']}",
            "KAI_WIFI_STATE": str(state),
            "KAI_WIFI_NOW": str(now),
        }
        result = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True)
        assert result.returncode == 0, result.stderr
        return [line for line in calls.read_text().splitlines() if line]

    return once


def _reconnected(calls: list[str]) -> bool:
    return any("connection up RESNET-PROTECTED" in c for c in calls)


def test_a_healthy_link_is_left_alone(run) -> None:
    assert run(route=ROUTE) == []


def test_one_miss_is_not_enough(run) -> None:
    """A normal roam heals in seconds; a single empty check must not act."""
    assert not _reconnected(run())


def test_two_misses_in_a_row_reconnect(run) -> None:
    run()
    calls = run()
    assert _reconnected(calls)
    assert any("logger" in c and "reactivating" in c for c in calls)


def test_a_healthy_check_resets_the_count(run) -> None:
    run()
    run(route=ROUTE)
    assert not _reconnected(run())


def test_it_does_not_trample_networkmanager_mid_activation(run) -> None:
    """70 is 'getting IP configuration': NetworkManager's own retry at work."""
    run(device_state=70)
    assert not _reconnected(run(device_state=70))


def test_the_state_it_was_built_for_is_acted_on(run) -> None:
    """100 = 'connected' with no IPv4 route: the IPv6-only trap itself."""
    run(device_state=100)
    assert _reconnected(run(device_state=100))


def test_it_cools_down_after_acting(run) -> None:
    run(now=10_000)
    assert _reconnected(run(now=10_010))
    run(now=10_070)
    assert not _reconnected(run(now=10_130))  # 120 s since acting: wait
    assert _reconnected(run(now=10_320))  # 310 s: still down, act again


def test_a_failed_reconnect_is_logged_and_still_exits_zero(run) -> None:
    run(up_ok=False)
    calls = run(up_ok=False)
    assert any("could not reactivate" in c for c in calls)
