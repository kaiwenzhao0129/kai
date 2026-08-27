"""The stop switch and the audit log.

`POST /governance/stop` is the most important route in Kai. Everything else here
exists so a person can find out what happened; that one exists so they can make
it stop happening.

It is deliberately not authenticated differently from anything else. A stop
switch behind an extra credential is a stop switch nobody can reach in the
thirty seconds when they need it, and the backend is already either loopback or
token-protected (`config.py` refuses to start otherwise).
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from kai.backend.deps import GovernorDep
from kai.backend.schemas import (
    AuditEvent,
    GovernanceStatus,
    StopRequest,
    StopState,
)
from kai.governance import Outcome

router = APIRouter(prefix="/governance", tags=["governance"])


def _stop(state) -> StopState:
    return StopState(active=state.active, reason=state.reason, at=state.at, by=state.by)


@router.get("", response_model=GovernanceStatus, summary="Limits and current load")
def status(governor: GovernorDep) -> GovernanceStatus:
    limits = governor.limits
    return GovernanceStatus(
        stop=_stop(governor.stop_state()),
        timeout_seconds=limits.timeout_seconds,
        per_minute=limits.per_minute,
        per_minute_per_tool=limits.per_minute_per_tool,
        calls_last_minute=governor.rate(),
    )


@router.post("/stop", response_model=StopState, summary="Halt everything")
def stop(request: StopRequest, governor: GovernorDep) -> StopState:
    """Stop Kai acting. Survives a restart; only a human releases it.

    Refuses `READ` as well as writes. An emergency stop means *do nothing*, and
    a halt with exceptions is a halt somebody has to reason about at exactly the
    moment they have no attention to spare.
    """
    return _stop(governor.stop(reason=request.reason, by=request.by))


@router.post("/resume", response_model=StopState, summary="Release the stop")
def resume(governor: GovernorDep, by: str = "user") -> StopState:
    return _stop(governor.resume(by=by))


@router.get("/audit", response_model=list[AuditEvent], summary="What Kai did")
def audit(
    governor: GovernorDep,
    tool: str | None = None,
    outcome: Outcome | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[AuditEvent]:
    """Most recent first. Append-only; nothing here can be edited or deleted."""
    return [
        AuditEvent(
            id=event.id,
            at=event.at,
            tool=event.tool,
            permission=event.permission,
            outcome=event.outcome.value,
            ok=event.ok,
            reason=event.reason,
            duration_ms=(
                round(event.duration_ms, 1) if event.duration_ms is not None else None
            ),
            arguments=event.arguments,
        )
        for event in governor.events(tool=tool, outcome=outcome, limit=limit)
    ]
