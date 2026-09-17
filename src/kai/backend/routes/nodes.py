"""Node endpoints.

Read-only. Nothing here sends work anywhere - the registry knows what exists and
whether it answered, and deciding what to do with that is Module 12.

`POST /nodes/refresh` is the one exception to read-only, and only in the sense
that probing changes what the registry believes. It costs at most
`TIMEOUT_SECONDS` per node and touches nothing on the nodes themselves.
"""

from __future__ import annotations

from fastapi import APIRouter

from kai.backend.deps import NodesDep
from kai.backend.schemas import NodeModel, NodeResponse
from kai.nodes import Node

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


@router.get("/{name}", response_model=NodeResponse, summary="Read one node")
def show(name: str, nodes: NodesDep) -> NodeResponse:
    return _to_schema(nodes.get(name))
