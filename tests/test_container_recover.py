"""The container-recovery guard's decisions.

Shell, tested like the Wi-Fi and Ollama watchdogs: stub `ip`, `docker` and
`logger` on PATH and record what the script did. The fault - Caddy up with no
network after a slow Wi-Fi boot - happens only at a real boot in the dorm, so
the decisions are pinned here instead.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "kai-container-recover.sh"

ADDRESS = "5: tailscale0    inet 100.68.170.10/32 scope global tailscale0"


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def run(tmp_path):
    """Run the script once against a fake Docker; return what it did."""
    binaries = tmp_path / "bin"
    binaries.mkdir()
    calls = tmp_path / "calls"
    project = tmp_path / "kaiwenlab-media"
    project.mkdir()

    def once(
        *,
        address: str = ADDRESS,
        running_nets: str = "1",
        mode: str = "kaiwenlab-media_default",
        exited: bool = False,
        policy: str = "unless-stopped",
        error: str = "",
        compose: bool = True,
    ) -> list[str]:
        calls.write_text("")
        _stub(binaries, "ip", f"echo '{address}'" if address else "exit 0")
        _stub(binaries, "logger", f'echo "logger $*" >> "{calls}"')
        # Longest key first: `case` takes the first match, and the project
        # key is a prefix of two of the others.
        labels = {
            "com.docker.compose.project.working_dir": str(project) if compose else "",
            "com.docker.compose.project.config_files": f"{project}/docker-compose.yml",
            "com.docker.compose.service": "caddy" if compose else "",
            "com.docker.compose.project": "kaiwenlab-media" if compose else "",
        }
        label_cases = "\n".join(
            f'  *"{key}"*) echo "{value}" ;;' for key, value in labels.items()
        )
        _stub(
            binaries,
            "docker",
            f'''case "$*" in
  "ps -q") echo {"" if exited else "c1"} ;;
  "ps -aq"*) echo {"c2" if exited else ""} ;;
  inspect*) case "$*" in
{label_cases}
    *NetworkMode*) echo "{mode}" ;;
    *Networks*) echo "{running_nets}" ;;
    *RestartPolicy*) echo "{policy}" ;;
    *State.Error*) echo "{error}" ;;
    *.Name*) echo "/caddy" ;;
  esac ;;
  *) echo "docker $*" >> "{calls}" ;;
esac''',
        )
        env = {**os.environ, "PATH": f"{binaries}:{os.environ['PATH']}"}
        result = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True)
        assert result.returncode == 0, result.stderr
        return [line for line in calls.read_text().splitlines() if line]

    return once


def test_a_healthy_stack_is_left_alone(run) -> None:
    assert run() == []


def test_caddy_without_a_network_is_recreated_through_compose(run) -> None:
    calls = run(running_nets="0")
    compose = [c for c in calls if c.startswith("docker compose")]
    assert len(compose) == 1
    assert "-p kaiwenlab-media" in compose[0]
    assert "up -d --force-recreate caddy" in compose[0]
    assert any("recreated caddy" in c for c in calls)


def test_nothing_is_touched_before_the_address_exists(run) -> None:
    """Recreating before tailscale0 has an address lands it broken again."""
    assert run(address="", running_nets="0") == []


@pytest.mark.parametrize("mode", ["host", "none"])
def test_host_and_none_networking_have_no_networks_by_design(run, mode) -> None:
    assert run(running_nets="0", mode=mode) == []


def test_a_container_outside_compose_is_restarted(run) -> None:
    calls = run(running_nets="0", compose=False)
    assert "docker restart c1" in calls


def test_a_failed_bind_is_started_again(run) -> None:
    error = "listen tcp 100.68.170.10:443: bind: cannot assign requested address"
    calls = run(exited=True, error=error)
    assert "docker start c2" in calls


@pytest.mark.parametrize(
    ("policy", "error"),
    [
        ("unless-stopped", ""),  # stopped on purpose: no error
        ("no", "bind: cannot assign requested address"),  # never meant to restart
        ("unless-stopped", "exec format error"),  # a different failure
    ],
)
def test_other_stopped_containers_stay_stopped(run, policy, error) -> None:
    assert run(exited=True, policy=policy, error=error) == []
