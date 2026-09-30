"""What Kai's own machines are doing: the card, the containers, the nodes.

Module F's first rung, and deliberately only a first rung. Every tool here is
**READ**: it looks, it reports, and it changes nothing. Restarting a container
or unloading a model would be one confirmation away from a model deciding to
do it, and none of that is needed to answer the questions these exist for:

    "Is the voice server up?"          -> container_status
    "Why is she slow today?"           -> gpu_status (a chat model split onto
                                          the CPU runs at a third of its speed,
                                          and no check below 10 tok/s sees it)
    "Is the gaming PC on?"             -> node_status

## Nothing the model says reaches a shell

The commands are fixed argument lists, never strings, and never built from
arguments. `container_status` filters by name *after* `docker ps` returns, in
Python, so a name like `x; rm -rf ~` is a substring that matches nothing.

## A missing GPU is an ordinary answer

The 3080 is an eGPU, one cable away from gone (CLAUDE.md, 2026-09-14). "No
NVIDIA GPU is visible" is a result, not an error - the same stance the
watchdog takes.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from kai.tools.base import Parameter, Permission, Result

COMMAND_TIMEOUT_S = 5.0
"""A status command that has not answered in five seconds is itself the
finding - `nvidia-smi` hangs exactly when the card is in trouble."""

FULLY_ON_GPU = 0.999


def _run(argv: list[str]) -> tuple[bool, str]:
    """Run a fixed command. (ok, stdout or the reason it failed)."""
    if shutil.which(argv[0]) is None:
        return False, f"{argv[0]} is not installed here"
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell, no user input
            argv,
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"{argv[0]} did not answer in {COMMAND_TIMEOUT_S:g}s"
    if done.returncode != 0:
        reason = (done.stderr or done.stdout).strip().splitlines()
        return False, reason[-1] if reason else f"{argv[0]} exited {done.returncode}"
    return True, done.stdout


def gpus() -> tuple[list[dict[str, Any]], str | None]:
    """Each NVIDIA card's memory, load and temperature; or why there is none."""
    ok, out = _run(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
            "--format=csv,noheader,nounits",
        ]
    )
    if not ok:
        return [], out
    cards: list[dict[str, Any]] = []
    for row in out.strip().splitlines():
        name, used, total, load, temp = (p.strip() for p in row.split(","))
        cards.append(
            {
                "name": name,
                "memory_used_mib": int(used),
                "memory_total_mib": int(total),
                "utilization_percent": int(load),
                "temperature_c": int(temp),
            }
        )
    return cards, None


class GpuStatus:
    """The card, and where the models on it actually sit."""

    name = "gpu_status"
    description = (
        "Report the GPU's memory, load and temperature, and which models are "
        "loaded - including whether each sits fully on the GPU or is split onto "
        "the CPU (which makes it several times slower)."
    )
    permission = Permission.READ
    parameters: tuple[Parameter, ...] = ()

    def __init__(self, ollama_url: str, chat_model: str | None = None) -> None:
        self._ollama = ollama_url.rstrip("/")
        self._chat_model = chat_model

    def run(self, arguments: Mapping[str, Any]) -> Result:
        del arguments
        lines: list[str] = []
        data: dict[str, Any] = {"gpus": [], "models": []}

        cards, problem = gpus()
        for gpu in cards:
            data["gpus"].append(gpu)
            lines.append(
                f"{gpu['name']}: {gpu['memory_used_mib'] / 1024:.1f} of "
                f"{gpu['memory_total_mib'] / 1024:.1f} GiB used, "
                f"{gpu['utilization_percent']}% busy, {gpu['temperature_c']}°C"
            )
        if problem is not None:
            lines.append(f"No NVIDIA GPU is visible ({problem}).")

        try:
            with urllib.request.urlopen(
                f"{self._ollama}/api/ps", timeout=COMMAND_TIMEOUT_S
            ) as reply:
                loaded = json.loads(reply.read()).get("models", [])
        except (OSError, ValueError) as exc:
            lines.append(f"The model server did not answer: {exc}")
            loaded = []
        for model in loaded:
            size = model.get("size") or 0
            on_gpu = (model.get("size_vram") or 0) / size if size else 0.0
            entry = {
                "name": model.get("name"),
                "context": model.get("context_length"),
                "size_gib": round(size / 2**30, 2),
                "on_gpu": round(on_gpu, 3),
            }
            data["models"].append(entry)
            chat = self._is_chat_model(str(entry["name"]))
            entry["chat_model"] = chat
            if on_gpu >= FULLY_ON_GPU:
                where = "fully on the GPU"
            elif chat:
                # The one split that matters: every reply runs through it.
                where = (
                    f"only {on_gpu:.0%} on the GPU, the rest on the CPU - this is "
                    "the chat model, so replies are several times slower"
                )
            else:
                # The embedder sits mostly on the CPU on purpose and costs
                # ~44 ms a lookup there; calling that "slow" would send Kai
                # looking for a problem that is not one.
                where = f"{on_gpu:.0%} on the GPU, the rest on the CPU"
            lines.append(
                f"{entry['name']} (context {entry['context']}): "
                f"{entry['size_gib']} GiB, {where}"
            )
        if not loaded and not any("did not answer" in line for line in lines):
            lines.append("No model is loaded right now.")
        return Result(tool=self.name, ok=True, output="\n".join(lines), data=data)

    def _is_chat_model(self, name: str) -> bool:
        """Ollama reports `qwen3:14b`, or `embeddinggemma:latest` for a model
        configured as plain `embeddinggemma` - the same model either way."""
        if not self._chat_model:
            return False
        return _tagged(name) == _tagged(self._chat_model)


def _tagged(name: str) -> str:
    return name if ":" in name else f"{name}:latest"


class ContainerStatus:
    """Which services are up: Ollama, GPT-SoVITS, Jellyfin and the rest."""

    name = "container_status"
    description = (
        "List the Docker containers on this machine and whether each is "
        "running, e.g. the model server (ollama) or the voice (gpt-sovits)."
    )
    permission = Permission.READ
    parameters = (
        Parameter(
            name="name",
            description="Only containers whose name contains this, e.g. sovits",
            required=False,
        ),
    )

    def run(self, arguments: Mapping[str, Any]) -> Result:
        wanted = str(arguments.get("name") or "").strip().lower()
        ok, out = _run(["docker", "ps", "--all", "--format", "{{json .}}"])
        if not ok:
            return Result(
                tool=self.name, ok=False, output=f"Cannot list containers: {out}"
            )
        containers = []
        for row in out.strip().splitlines():
            try:
                item = json.loads(row)
            except ValueError:
                continue
            name = str(item.get("Names", ""))
            if wanted and wanted not in name.lower():
                continue
            containers.append(
                {
                    "name": name,
                    "state": item.get("State", ""),
                    "status": item.get("Status", ""),
                    "image": item.get("Image", ""),
                }
            )
        if not containers:
            output = (
                f"No container name contains {wanted!r}."
                if wanted
                else "No containers exist on this machine."
            )
        else:
            output = "\n".join(
                f"{c['name']}: {c['state']} ({c['status']})" for c in containers
            )
        return Result(
            tool=self.name, ok=True, output=output, data={"containers": containers}
        )


class NodeStatus:
    """The machines Kai can run models on, as last probed."""

    name = "node_status"
    description = (
        "Report each machine Kai can run models on - this one and the gaming "
        "PC - whether it is reachable, and which models it has loaded."
    )
    permission = Permission.READ
    parameters: tuple[Parameter, ...] = ()

    def __init__(self, nodes: Callable[[], Any]) -> None:
        # Resolved when the tool runs: the registry is built after the tools.
        self._nodes = nodes

    def run(self, arguments: Mapping[str, Any]) -> Result:
        del arguments
        registry = self._nodes()
        if registry is None:
            return Result(
                tool=self.name, ok=True, output="No compute nodes are configured."
            )
        lines, data = [], []
        for node in registry.list():
            loaded = [m.name for m in node.models if m.loaded]
            entry = {
                "name": node.name,
                "status": node.status.value,
                "present": node.present,
                "latency_ms": node.latency_ms,
                "loaded": loaded,
                "last_seen": node.last_seen.isoformat() if node.last_seen else None,
                "error": node.error,
            }
            data.append(entry)
            where = f"{node.latency_ms:.1f} ms" if node.latency_ms else "never answered"
            models = ", ".join(loaded) if loaded else "nothing loaded"
            line = f"{node.name}: {node.status.value} ({where}); {models}"
            if node.error and not node.present:
                line += f" - {node.error}"
            lines.append(line)
        return Result(
            tool=self.name,
            ok=True,
            output="\n".join(lines) or "No compute nodes are configured.",
            data={"nodes": data},
        )


def infra_tools(
    ollama_url: str, nodes: Callable[[], Any], chat_model: str | None = None
) -> tuple[Any, ...]:
    return (GpuStatus(ollama_url, chat_model), ContainerStatus(), NodeStatus(nodes))
