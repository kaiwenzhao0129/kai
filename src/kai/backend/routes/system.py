"""Health and status.

`/health` answers without touching the model, so it stays fast and is safe for a
supervisor to poll - and since Module 23 it can answer `degraded`, naming the
components that are not working. `/status` deliberately does reach the model
backend, because its job is to report whether the thing actually works.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from kai import __version__
from kai.backend.deps import (
    BrainDep,
    ConfigDep,
    GovernorDep,
    MemoryDep,
    NodesDep,
    PersonalityDep,
    PlannerDep,
    RecorderDep,
    SpeechDep,
    ToolsDep,
)
from kai.backend.schemas import HealthResponse, ModuleStatus, StatusResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
def health(request: Request) -> HealthResponse:
    """Cheap. Does not contact the model.

    Asks the runtime what state its components are in, which is a few boolean
    reads - no store is queried and no model is touched, so this stays safe for
    a supervisor to poll every few seconds. Most components have no check at
    all; the ones that do are the background threads, which can die without
    anybody finding out.
    """
    runtime = getattr(request.app.state, "runtime", None)
    failing = runtime.failing() if runtime is not None else []
    return HealthResponse(
        status="degraded" if failing else "ok",
        version=__version__,
        failing=failing,
    )


@router.get("/status", response_model=StatusResponse, summary="What is running")
def status(
    config: ConfigDep,
    brain: BrainDep,
    governor: GovernorDep,
    recorder: RecorderDep,
    memory: MemoryDep,
    nodes: NodesDep,
    tools: ToolsDep,
    personality: PersonalityDep,
    planner: PlannerDep,
    speech: SpeechDep,
) -> StatusResponse:
    """Reports real state, including whether the model backend answers."""
    from kai.__main__ import IMPLEMENTED, PENDING

    modules = [
        ModuleStatus(name=name, implemented=True, spec=f"specs/{name}")
        for name in IMPLEMENTED
    ] + [
        ModuleStatus(name=name, implemented=False, spec=f"specs/{name}")
        for name in PENDING
    ]
    return StatusResponse(
        version=__version__,
        environment=config.env,
        brain_provider=brain.provider,
        brain_model=brain.model,
        brain_available=brain.available(),
        brain_streaming=brain.supports_streaming(),
        memories=memory.count(),
        stopped=governor.stopped,
        checks_failing=recorder.health()["failing"],
        calls_last_minute=governor.rate(),
        nodes=len(nodes.list()),
        nodes_present=len(nodes.present()),
        tools_enabled=tools.enabled,
        personality=personality.profile.name,
        active_plans=len(planner.list(limit=100)),
        speech_backend=speech.backend,
        speech_available=speech.available(),
        modules=modules,
    )
