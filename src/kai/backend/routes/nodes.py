"""Node endpoints.

Read-only. Nothing here sends work anywhere - the registry knows what exists and
whether it answered, and deciding what to do with that is Module 12.

`POST /nodes/refresh` is the one exception to read-only, and only in the sense
that probing changes what the registry believes. It costs at most
`TIMEOUT_SECONDS` per node and touches nothing on the nodes themselves.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter

from kai.backend.deps import ConfigDep, NodesDep
from kai.backend.schemas import NodeModel, NodeResponse
from kai.brain.adapters.ollama import in_flight
from kai.nodes import Node
from kai.nodes.probes import loaded_models
from kai.tools.builtin.infra import gpus

router = APIRouter(prefix="/nodes", tags=["nodes"])


def _to_schema(node: Node) -> NodeResponse:
    return NodeResponse(
        name=node.name,
        base_url=node.base_url,
        runtime=node.runtime.value,
        role=node.role,
        status=node.status.value,
        latency_ms=round(node.latency_ms, 1) if node.latency_ms else None,
        last_seen=node.last_seen,
        error=node.error,
        models=[
            NodeModel(
                name=model.name,
                capabilities=list(model.capabilities),
                context_tokens=model.context_tokens,
                loaded=model.loaded,
                vram_bytes=model.vram_bytes,
            )
            for model in node.models
        ],
    )


@router.get("", response_model=list[NodeResponse], summary="What machines exist")
def index(nodes: NodesDep) -> list[NodeResponse]:
    """Every node, most usable first. Reports the last known state.

    Does not probe: a status page that health-checks the world on every render
    turns a dead node into a slow page.
    """
    return [_to_schema(node) for node in nodes.list()]


@router.post("/refresh", response_model=list[NodeResponse], summary="Probe them now")
def refresh(nodes: NodesDep, name: str | None = None) -> list[NodeResponse]:
    """Health-check every node, or one by name."""
    return [_to_schema(node) for node in nodes.refresh(name)]


FULLY_ON_GPU = 0.999
"""Below this share of a model in VRAM, it has spilled onto the CPU."""


@router.get("/compute", summary="What is loaded where, this second")
def compute(nodes: NodesDep, config: ConfigDep) -> dict[str, Any]:
    """The console's compute strip: the local card, what each machine holds in
    memory, what is loading or answering, and which machine does which job.

    Unlike `GET /nodes` this asks the machines now, with a short timeout - a
    model loading is over in ten seconds, and a registry refreshed every few
    minutes would never show it. Status only, so the page's cookie may read it.
    """
    labels = dict(config.backend.node_labels)
    known = list(nodes.list())
    local = config.nodes.local_name
    by_url = {node.base_url.rstrip("/"): node for node in known}

    def label(name: str | None) -> str | None:
        return labels.get(name, name) if name else None

    machines: list[dict[str, Any]] = []
    resident: dict[str, set[str]] = {}
    for node in known:
        held = loaded_models(node.runtime, node.base_url)
        # An embedding model sits on the CPU on purpose - it is small, and the
        # card is for the model that answers. Not a spill.
        embedders = {m.name for m in node.models if "embedding" in m.capabilities}
        models = []
        for entry in held or ():
            size = entry["size_bytes"]
            share = entry["vram_bytes"] / size if size else 0.0
            models.append(
                {
                    "name": entry["name"],
                    "vram_mib": round(entry["vram_bytes"] / 2**20),
                    "size_mib": round(size / 2**20),
                    "on_gpu": round(share, 3),
                    "spilled": bool(size)
                    and share < FULLY_ON_GPU
                    and entry["name"] not in embedders
                    # Before the registry has probed, the name is all there is.
                    and "embed" not in entry["name"],
                    "context_tokens": entry["context_tokens"],
                }
            )
        resident[node.name] = {model["name"] for model in models}
        machines.append(
            {
                "name": node.name,
                "local": node.name == local,
                "label": label(node.name),
                "status": node.status.value if held is None else "online",
                "known": held is not None,
                "last_seen": node.last_seen.isoformat() if node.last_seen else None,
                "link": (
                    "direct cable"
                    if urlsplit(node.base_url).hostname
                    == config.backend.gaming_pc_direct_host
                    else "Tailscale"
                    if urlsplit(node.base_url).hostname
                    == config.backend.gaming_pc_tailscale_host
                    else "local"
                    if node.name == local
                    else "unknown"
                ),
                "models": models,
            }
        )

    busy = []
    now = time.time()
    for call in in_flight():
        where = by_url.get(call["base_url"].rstrip("/"))
        name = where.name if where else None
        if call["answering"]:
            state = "answering"
        elif name is not None and call["model"] not in resident.get(name, set()):
            state = "loading"
        else:
            state = "thinking"
        busy.append(
            {
                "node": name,
                "label": label(name),
                "model": call["model"],
                "state": state,
                "seconds": round(now - call["since"], 1),
            }
        )

    vision_node = by_url.get(config.vision.base_url.rstrip("/"))
    vision_name = vision_node.name if vision_node else local
    routes: dict[str, Any] = {
        "chat": {"node": local, "label": label(local), "model": config.brain.model}
    }
    if config.vision.model:
        routes["vision"] = {
            "node": vision_name,
            "label": label(vision_name),
            "model": config.vision.model,
        }
    if config.deep_think.enabled:
        routes["deep think"] = {
            "node": "gaming-pc",
            "label": label("gaming-pc"),
            "model": config.deep_think.model,
        }
    if config.brain.adult_model:
        routes["uncensored"] = {
            "node": local,
            "label": label(local),
            "model": config.brain.adult_model,
        }
        routes["checker"] = {
            "node": local,
            "label": label(local),
            "model": config.brain.adult_judge or config.brain.adult_model,
        }

    cards, problem = gpus()
    return {
        "gpus": cards,
        "gpu_problem": problem,
        "nodes": machines,
        "busy": busy,
        "routes": routes,
    }


@router.get("/{name}", response_model=NodeResponse, summary="Read one node")
def show(name: str, nodes: NodesDep) -> NodeResponse:
    return _to_schema(nodes.get(name))
