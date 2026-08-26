"""Routing decisions, exposed so they can be argued with.

Read-only, and it sends nothing anywhere. The value is being able to ask "where
would this go, and why" without having to make the request first - which is the
difference between a routing policy you can review and one you infer from
behaviour.
"""

from __future__ import annotations

from fastapi import APIRouter

from kai.backend.deps import NodesDep
from kai.backend.schemas import RouteChoice, RouteRequest, RouteResponse
from kai.router import Route, Router, Task, TaskKind

router = APIRouter(prefix="/route", tags=["router"])


def _choice(route: Route) -> RouteChoice:
    return RouteChoice(
        node=route.node.name,
        model=route.model.name,
        runtime=route.node.runtime.value,
        latency_ms=(round(route.node.latency_ms, 1) if route.node.latency_ms else None),
        reason=route.reason,
    )


@router.post("", response_model=RouteResponse, summary="Where would this go?")
def choose(request: RouteRequest, nodes: NodesDep) -> RouteResponse:
    """Decide, without doing. Reports the choice and the failover order.

    Answers from the registry's last known state rather than probing: a routing
    question should be cheap enough to ask about every request, and a decision
    that health-checks the world first is not.
    """
    options = Router(nodes).alternatives(
        Task(
            kind=request.kind,
            priority=request.priority,
            needs_tools=request.needs_tools,
            context_tokens=request.context_tokens,
            model=request.model,
        )
    )
    return RouteResponse(
        chosen=_choice(options[0]) if options else None,
        alternatives=[_choice(option) for option in options[1:]],
    )


@router.get("/capabilities", summary="What kinds of work can be served now")
def capabilities(nodes: NodesDep) -> dict[str, bool]:
    """One boolean per task kind, from what is present this moment.

    `false` means no model currently reachable reported the capability - which
    is a fact about the registry, not a permanent statement about Kai.
    """
    engine = Router(nodes)
    return {kind.value: engine.can(kind) for kind in TaskKind}
