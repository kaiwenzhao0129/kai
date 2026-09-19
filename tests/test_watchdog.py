"""The Ollama watchdog's decision matrix.

Shell, tested by running it with stub `nvidia-smi`, `docker` and `logger` on
PATH. Worth the trouble: the previous watchdog was three lines that looked
obviously correct and sat beside a three-day outage doing nothing, because
nobody had written down what it was supposed to decide.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "kai-ollama-watchdog.sh"

# Column padding is trimmed to fit; the PROCESSOR strings are verbatim from the
# host, and they are the only part the script reads.
ON_GPU = """NAME       ID     SIZE     PROCESSOR    CONTEXT    UNTIL
qwen3:14b  abc    10 GB    100% GPU     16384      Forever
"""

ON_CPU = """NAME            ID     SIZE      PROCESSOR    CONTEXT    UNTIL
qwen3:14b       abc    17 GB     100% CPU     16384      Forever
embeddinggemma  def    680 MB    100% CPU     2048       Forever
"""

PARTIAL_SPILL = """NAME            ID   SIZE      PROCESSOR         CONTEXT  UNTIL
qwen3:14b       abc  10 GB     100% GPU          16384    Forever
embeddinggemma  def  708 MB    91%/9% CPU/GPU    2048     Forever
"""


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def harness(tmp_path):
    """A fake world, and a log of what the script did to it."""
    binaries = tmp_path / "bin"
    binaries.mkdir()
    calls = tmp_path / "calls"
    stamp = tmp_path / "stamp"
    seen = tmp_path / "seen"

    def build(*, gpu_present=True, ollama_ps=ON_GPU, compute_apps=1, now=None):
        # Truncated per run, so each call returns only what *this* run did.
        # The stamp file deliberately survives, which is what lets the cooldown
        # test span two runs.
        calls.write_text("")
        _stub(
            binaries,
            "nvidia-smi",
            # Counted with a `while`, not `seq`. **BSD `seq` counts down**:
            # `seq 1 0` prints `1\n0` on macOS where GNU prints nothing, so
            # the stub for an *idle* GPU reported two compute apps, the script
            # correctly declined to restart a busy card, and two tests failed
            # on a developer machine while passing on the host. The script was
            # never at fault; the fake world was.
            f'''if [ "${{1:-}}" = "-L" ]; then exit {0 if gpu_present else 1}; fi
echo "nvidia-smi $*" >> "{calls}"
i=0
while [ "$i" -lt {compute_apps} ]; do echo "$i"; i=$((i + 1)); done''',
        )
        _stub(
            binaries,
            "docker",
            f'''echo "docker $*" >> "{calls}"
if [ "${{1:-}}" = "exec" ]; then cat <<'EOF'
{ollama_ps}EOF
fi''',
        )
        _stub(binaries, "logger", f'echo "logger $*" >> "{calls}"')
        if now is not None:
            # A stubbed clock, so persistence can be tested without waiting
            # two minutes for it.
            _stub(binaries, "date", f"echo {now}")

        script = (
            SCRIPT.read_text()
            .replace("STAMP=/run/kai-ollama-watchdog.last-restart", f"STAMP={stamp}")
            .replace("SEEN=/run/kai-ollama-watchdog.cpu-since", f"SEEN={seen}")
        )
        run = tmp_path / "watchdog.sh"
        run.write_text(script)

        subprocess.run(
            ["/bin/sh", str(run)],
            env={**os.environ, "PATH": f"{binaries}:{os.environ['PATH']}"},
            check=False,
            timeout=30,
        )
        return calls.read_text() if calls.exists() else ""

    return build


def test_absent_gpu_touches_nothing(harness) -> None:
    """A card that is not on the bus is a hardware question. Restarting a
    container that is correctly refusing to start only churns it."""
    assert harness(gpu_present=False) == ""


def test_a_stopped_container_is_started(harness) -> None:
    """The original fault: the eGPU absent at boot, so the container never
    started and a restart policy had nothing to restart."""
    assert "docker start ollama" in harness()


def test_cpu_fallback_with_an_idle_gpu_is_restarted(harness) -> None:
    """The fault that cost three days. Believed on the second sighting, two
    minutes after the first - see `test_a_model_load_is_not_a_fault`."""
    assert "docker restart" not in harness(ollama_ps=ON_CPU, compute_apps=0, now=1000)
    calls = harness(ollama_ps=ON_CPU, compute_apps=0, now=1200)
    assert "docker restart ollama" in calls
    assert "logger" in calls


def test_a_model_load_is_not_a_fault(harness) -> None:
    """The bug this guard exists for, and it was a real outage.

    Changing `num_ctx` forces a reload, and while that runs `ollama ps` reports
    the model at 100% CPU with nothing yet on the GPU - character for character
    the restart condition. On 2026-09-03 the watchdog ticked mid-load,
    restarted the container, and killed an in-flight request 72 seconds in.

    A load takes 7-25 s on this host, so it cannot survive the confirmation
    window.
    """
    assert "docker restart" not in harness(ollama_ps=ON_CPU, compute_apps=0, now=1000)
    # ...the load finishes, and the next tick sees a healthy GPU.
    assert "docker restart" not in harness(ollama_ps=ON_GPU, compute_apps=1, now=1060)
    # A later blip must start counting again, not inherit the earlier sighting.
    assert "docker restart" not in harness(ollama_ps=ON_CPU, compute_apps=0, now=1120)


def test_a_brief_fallback_never_accumulates(harness) -> None:
    """Two sightings an hour apart with health in between are not persistence."""
    harness(ollama_ps=ON_CPU, compute_apps=0, now=1000)
    harness(ollama_ps=ON_GPU, compute_apps=1, now=1060)
    assert "docker restart" not in harness(ollama_ps=ON_CPU, compute_apps=0, now=4600)


def test_a_healthy_container_is_not_restarted(harness) -> None:
    assert "docker restart" not in harness(ollama_ps=ON_GPU, compute_apps=1)


def test_a_partial_spill_is_left_alone(harness) -> None:
    """Measured on the host, 2026-09-03. With qwen3:14b at a 16384 context
    holding 10 GB of 12, embeddinggemma lands at `91%/9% CPU/GPU`. That is a
    capacity decision for a human, not a fault to restart - and it does not
    match `100% CPU` either."""
    assert "docker restart" not in harness(ollama_ps=PARTIAL_SPILL, compute_apps=2)


def test_a_busy_gpu_is_never_restarted(harness) -> None:
    """A model that genuinely does not fit falls back for a reason no restart
    will change. An idle card underneath the fallback is what makes it
    spurious."""
    assert "docker restart" not in harness(ollama_ps=ON_CPU, compute_apps=2)


def test_nothing_loaded_is_not_a_fault(harness) -> None:
    assert "docker restart" not in harness(ollama_ps="", compute_apps=0)


def test_the_cooldown_stops_a_restart_loop(harness) -> None:
    """A restart that did not help must not become a restart every minute."""
    harness(ollama_ps=ON_CPU, compute_apps=0, now=1000)
    assert "docker restart ollama" in harness(
        ollama_ps=ON_CPU, compute_apps=0, now=1200
    )
    assert "docker restart ollama" not in harness(
        ollama_ps=ON_CPU, compute_apps=0, now=1400
    )


def test_the_script_is_executable_and_valid_shell() -> None:
    assert os.access(SCRIPT, os.X_OK), "the unit runs it directly"
    subprocess.run(["/bin/sh", "-n", str(SCRIPT)], check=True, timeout=30)
