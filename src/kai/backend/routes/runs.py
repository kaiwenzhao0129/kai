"""Run endpoints.

The one thing worth reading closely is `POST /runs/{id}/approve`. Everything
else here is bookkeeping; that route is where a person's decision becomes an
action, and it is the only route in Kai that can cause a write the user did not
ask for by name.

It still cannot cause one they did not *see*. The body names proposal ids that
the server issued, for writes the server already described in full, and the
tool manager re-checks its own token against the exact arguments before
anything runs.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from kai.backend.deps import BrainDep, OrchestratorDep, RunsDep
from kai.backend.orchestrator import Orchestrator
from kai.backend.schemas import (
    ApproveRunRequest,
    RunProposal,
    RunResponse,
    RunStep,
    StartRunRequest,
)
from kai.orchestrator import Run, RunStatus

router = APIRouter(prefix="/runs", tags=["runs"])


def _to_schema(run: Run) -> RunResponse:
    # Which other queued proposals each one collides with. Computed once here
    # rather than per proposal, so a batch of fourteen is not fourteen scans.
    collisions: dict[int, list[int]] = {}
    for group in run.conflicts:
        ids = [p.id for p in group]
        for proposal in group:
            collisions[proposal.id] = [i for i in ids if i != proposal.id]

    return RunResponse(
        id=run.id,
        goal=run.goal,
        plan_id=run.plan_id,
        status=run.status.value,
        trace=run.trace,
        stopped=run.stopped,
        steps=[
            RunStep(
                position=step.position,
                description=step.description,
                answer=step.answer,
                tools_used=list(step.tools_used),
                stopped=step.stopped,
            )
            for step in run.steps
        ],
        proposals=[
            RunProposal(
                id=p.id,
                tool=p.tool,
                arguments=p.arguments,
                permission=p.permission,
                summary=p.summary,
                state=p.state.value,
                detail=p.detail,
                target=p.target,
                conflicts_with=collisions.get(p.id, []),
            )
            for p in run.proposals
        ],
        awaiting=len(run.queued),
        conflicts=[[p.id for p in group] for group in run.conflicts],
    )


@router.post("", response_model=RunResponse, summary="Start a run")
def start(
    request: StartRunRequest,
    orchestrator: OrchestratorDep,
    brain: BrainDep,  # noqa: ARG001 - forces the brain to exist before planning
) -> RunResponse:
    """Draft a plan for the goal, then work it unless told not to."""
    run = orchestrator.start(request.goal)
    if request.advance:
        run = orchestrator.advance(run.id)
    return _to_schema(run)


@router.get("", response_model=list[RunResponse], summary="List runs")
def index(
    runs: RunsDep,
    status: RunStatus | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[RunResponse]:
    return [_to_schema(run) for run in runs.list(status=status, limit=limit)]


@router.get("/{run_id}", response_model=RunResponse, summary="Read one run")
def show(run_id: int, runs: RunsDep) -> RunResponse:
    return _to_schema(runs.get(run_id))


@router.post("/{run_id}/advance", response_model=RunResponse, summary="Carry on")
def advance(run_id: int, orchestrator: OrchestratorDep) -> RunResponse:
    """Work the plan further. A no-op on a run that is finished or waiting."""
    return _to_schema(orchestrator.advance(run_id))


@router.post(
    "/{run_id}/approve",
    response_model=RunResponse,
    summary="Answer a run's queued writes",
)
def approve(
    run_id: int, request: ApproveRunRequest, orchestrator: OrchestratorDep
) -> RunResponse:
    """Run the approved writes, refuse the rest, and continue."""
    return _to_schema(orchestrator.approve(run_id, request.approved))


@router.post("/{run_id}/cancel", response_model=RunResponse, summary="Call it off")
def cancel(run_id: int, orchestrator: OrchestratorDep) -> RunResponse:
    """Stop the run and reject anything it was holding."""
    return _to_schema(orchestrator.cancel(run_id))


__all__ = ["router", "Orchestrator"]
