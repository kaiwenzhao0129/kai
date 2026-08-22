"""Plan endpoints.

Creating a plan without supplying steps is the one place the backend composes
brain and planner - the planner decides what a plan is, the model supplies
wording, and neither imports the other.
"""

from __future__ import annotations

from fastapi import APIRouter

from kai.backend.deps import BrainDep, PlannerDep
from kai.backend.schemas import (
    AddStepRequest,
    CreatePlanRequest,
    PlanResponse,
    PlanStep,
    UpdatePlanRequest,
    UpdateStepRequest,
)
from kai.planner import Plan, PlanStatus, StepStatus

router = APIRouter(prefix="/plans", tags=["plans"])

DRAFT_PROMPT = (
    "Break this goal into 3 to 7 concrete steps. Reply with a numbered list "
    "and nothing else - no preamble, no closing remark. Each step must be a "
    "single actionable line.\n\nGoal: "
)


def _to_schema(plan: Plan, planner) -> PlanResponse:
    done, total = plan.progress
    nxt = plan.next_step
    return PlanResponse(
        id=plan.id,
        goal=plan.goal,
        status=plan.status.value,
        steps=[
            PlanStep(
                id=step.id,
                position=step.position,
                description=step.description,
                status=step.status.value,
                notes=step.notes,
            )
            for step in plan.steps
        ],
        done=done,
        total=total,
        next_step=nxt.description if nxt else None,
        summary=planner.summarise(plan),
    )


@router.post("", response_model=PlanResponse, summary="Create a plan")
def create_plan(
    request: CreatePlanRequest, planner: PlannerDep, brain: BrainDep
) -> PlanResponse:
    """Supply `steps` to create a plan directly, or omit them and the model
    drafts them from the goal."""
    if request.steps:
        plan = planner.create(request.goal, request.steps)
    else:
        plan = planner.draft(request.goal, lambda goal: brain.ask(DRAFT_PROMPT + goal))
    return _to_schema(plan, planner)


@router.get("", response_model=list[PlanResponse], summary="List plans")
def list_plans(
    planner: PlannerDep, status: str | None = "active", limit: int = 20
) -> list[PlanResponse]:
    plans = planner.list(status=PlanStatus(status) if status else None, limit=limit)
    return [_to_schema(plan, planner) for plan in plans]


@router.get("/{plan_id}", response_model=PlanResponse, summary="One plan")
def get_plan(plan_id: int, planner: PlannerDep) -> PlanResponse:
    return _to_schema(planner.get(plan_id), planner)


@router.patch("/{plan_id}", response_model=PlanResponse, summary="Change plan status")
def update_plan(
    plan_id: int, request: UpdatePlanRequest, planner: PlannerDep
) -> PlanResponse:
    plan = planner.set_status(plan_id, PlanStatus(request.status))
    return _to_schema(plan, planner)


@router.post("/{plan_id}/steps", response_model=PlanResponse, summary="Append a step")
def add_step(
    plan_id: int, request: AddStepRequest, planner: PlannerDep
) -> PlanResponse:
    """Plans change as you learn what they involve."""
    return _to_schema(planner.add_step(plan_id, request.description), planner)


@router.patch("/steps/{step_id}", response_model=PlanResponse, summary="Advance a step")
def update_step(
    step_id: int, request: UpdateStepRequest, planner: PlannerDep
) -> PlanResponse:
    """Finishing the last step finishes the plan, without a second call."""
    plan = planner.set_step(step_id, StepStatus(request.status), request.notes)
    return _to_schema(plan, planner)
