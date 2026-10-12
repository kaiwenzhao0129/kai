"""Health and status.

`/health` answers without touching the model, so it stays fast and is safe for a
supervisor to poll - and since Module 23 it can answer `degraded`, naming the
components that are not working. `/status` deliberately does reach the model
backend, because its job is to report whether the thing actually works.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast, get_args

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
    VoiceDep,
)
from kai.backend.schemas import (
    HealthResponse,
    ModuleStatus,
    StatusResponse,
    VoiceEngine,
    VoiceHealth,
)
from kai.logging import get_logger
from kai.speech.voice import Voice

log = get_logger(__name__)

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
def health(request: Request, recorder: RecorderDep) -> HealthResponse:
    """Cheap. Still does not contact the model.

    Two questions, and they are different: are the runtime's components alive,
    and does the assembled thing still behave. This used to answer only the
    first, on the reasoning that the second costs a generation and belongs to
    the self-checks.

    **The reasoning was wrong, and an incident proved it.** On 2026-09-12 the
    eGPU dropped off the USB4 bus, Ollama exited, and Kai could not answer
    anything for thirty hours. `brain-answers` failed every thirty minutes
    throughout and ntfy delivered every one. `/health` said `ok` the entire
    time, because no *component* had died - the threads were all running
    perfectly, with nothing to run against.

    This schema's own docstring already had the answer written down: *"A green
    light wired to nothing is worse than no light, because it is believed."*

    So it now also reports what the checks last found. That costs one indexed
    read of results already on disk - `latest_checks` is a single query over
    `check_results` - and still touches no model, so a supervisor can keep
    polling it every few seconds.

    **It never raises.** This is the liveness endpoint; a health check that
    500s because its own store is unavailable has answered the question in the
    least useful way possible.
    """
    runtime = getattr(request.app.state, "runtime", None)
    failing = runtime.failing() if runtime is not None else []

    checks_failing: list[str] = []
    since: datetime | None = None
    stale: str | None = None
    checks_state: Literal[
        "unknown", "passing", "failing", "skipped", "stale", "unavailable"
    ] = "unknown"
    skipped = 0
    last_run = None
    checks_error = None
    try:
        tally = recorder.health()
        checks_failing = [failure["name"] for failure in tally["failures"]]
        since = min((f["since"] for f in tally["failures"] if f["since"]), default=None)
        stale = _stale(request, tally)
        skipped = tally["skipped"]
        last_run = tally["last_run"]
        if stale:
            checks_state = "stale"
        elif checks_failing:
            checks_state = "failing"
        elif skipped:
            checks_state = "skipped"
        elif tally["checks"]:
            checks_state = "passing"
    except Exception:  # noqa: BLE001 - see the docstring
        log.exception("health could not read the checks")
        checks_state = "unavailable"
        checks_error = "Could not read recorded checks"

    return HealthResponse(
        status="degraded"
        if failing or checks_failing or stale or checks_error
        else "ok",
        checks_state=checks_state,
        checks_skipped=skipped,
        checks_last_run=last_run,
        checks_error=checks_error,
        version=__version__,
        failing=failing,
        checks_failing=checks_failing,
        failing_since=since,
        stale=stale,
    )


def _stale(request: Request, tally: dict[str, Any]) -> str | None:
    """Whether the thing that watches has itself stopped watching.

    The gap this incident pointed at twice over: a check that has not run is
    not a check that passed, and frozen results would report yesterday's health
    forever. Reported as a failure rather than merely noted, because a silent
    watcher is the failure mode the whole check suite exists to prevent.

    Three times the interval, so an ordinary restart does not trip it - the
    first pass after boot is due within one interval, and two missed in a row
    is a pattern rather than a gap. Having *never* run is not stale: a fresh
    install legitimately has no results, and reporting that as broken is how a
    red light gets ignored.
    """
    last = tally.get("oldest_run") or tally.get("last_run")
    if last is None:
        return None
    config = getattr(request.app.state, "config", None)
    every = getattr(getattr(config, "self_check", None), "every_minutes", 0) or 0
    if every <= 0:
        return None
    overdue = datetime.now(UTC) - last.astimezone(UTC)
    if overdue <= timedelta(minutes=every * 3):
        return None
    return (
        "some self-checks have not run for "
        f"{int(overdue.total_seconds() // 60)} minutes"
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
    voice: VoiceDep,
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
        voice_backend=voice.backend,
        voice_available=voice.available(),
        adult_available=bool(config.brain.adult_model),
        voice_health=_voice_health(voice),
        modules=modules,
    )


def _voice_health(voice: Voice) -> VoiceHealth | None:
    state = voice.health()
    if state.engine not in get_args(VoiceEngine):
        return None
    return VoiceHealth(
        engine=cast(VoiceEngine, state.engine),
        degraded=state.degraded,
        reason=state.reason,
        realtime_factor=state.realtime_factor,
        since=state.since,
    )
