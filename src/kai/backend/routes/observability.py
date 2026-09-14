"""What Kai did, and whether Kai still works.

The dashboard is the point of this module. Everything Kai knows about itself was
already available before, in four places that a person had to visit separately
and join in their head. One view is not a feature on top of that - it is the
difference between the information existing and being used.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from kai.backend.deps import (
    BrainDep,
    ConfigDep,
    GovernorDep,
    InterfaceDep,
    MemoryDep,
    NodesDep,
    PersonalityDep,
    RecorderDep,
    RunsDep,
    ToolsDep,
)
from kai.backend.schemas import (
    CheckFailure,
    CheckOutcome,
    CritiqueFinding,
    Dashboard,
    DashboardNode,
    GenerationRecord,
    ModelUsage,
    Recommendation,
    TraceView,
)
from kai.observability.advisor import Inventory, advise
from kai.orchestrator import RunStatus
from kai.router import Priority, TaskKind

router = APIRouter(prefix="/observability", tags=["observability"])


@router.get("/generations", response_model=list[GenerationRecord])
def generations(
    recorder: RecorderDep,
    trace: str | None = None,
    model: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[GenerationRecord]:
    """Every call to a model, newest first."""
    return [
        GenerationRecord(
            id=g.id,
            at=g.at,
            trace=g.trace,
            node=g.node,
            model=g.model,
            duration_ms=round(g.duration_ms, 1) if g.duration_ms else None,
            tokens=g.tokens,
            prompt_tokens=g.prompt_tokens,
            ok=g.ok,
            error=g.error,
        )
        for g in recorder.generations(trace=trace, model=model, limit=limit)
    ]


@router.get("/traces/{trace_id}", response_model=TraceView, summary="One whole story")
def show_trace(
    trace_id: str, recorder: RecorderDep, governor: GovernorDep
) -> TraceView:
    """Every generation and every tool call that belonged to one trace.

    This is the join. A run id gives `run:5`; ask for it and you get what the
    model was asked, what it decided to call, and what happened - in one place,
    which was the thing Module 19 could not do.
    """
    events = governor.events(trace_id=trace_id, limit=1000)
    calls = recorder.generations(trace=trace_id, limit=1000)
    return TraceView(
        trace=trace_id,
        generations=[
            GenerationRecord(
                id=g.id,
                at=g.at,
                trace=g.trace,
                node=g.node,
                model=g.model,
                duration_ms=round(g.duration_ms, 1) if g.duration_ms else None,
                tokens=g.tokens,
                prompt_tokens=g.prompt_tokens,
                ok=g.ok,
                error=g.error,
            )
            for g in calls
        ],
        tools=[
            {
                "tool": e.tool,
                "permission": e.permission,
                "outcome": e.outcome.value,
                "ok": e.ok,
                "reason": e.reason,
                "duration_ms": e.duration_ms,
                "at": e.at.isoformat(),
            }
            for e in events
        ],
    )


@router.get("/checks", response_model=list[CheckOutcome], summary="Past check results")
def checks(
    recorder: RecorderDep,
    name: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[CheckOutcome]:
    return [_check(c) for c in recorder.checks(name=name, limit=limit)]


@router.get(
    "/critique",
    response_model=list[CritiqueFinding],
    summary="What Kai has noticed about how it is functioning",
)
def critique(recorder: RecorderDep) -> list[CritiqueFinding]:
    """`specs/phase-4.md` §14, and it changes nothing.

    Distinct from `/checks` and from `/health`, which both answer "is this true
    right now". This answers "what has been going wrong lately", which no
    single verdict can say - and that gap is not theoretical here. During the
    thirty-hour outage of 2026-09-13 a green light stayed green because nothing
    was looking at how often it had been red.

    Cheap: it reads recorded history and runs no check and no model. Nothing is
    stored, because a stored finding describes a window that has since moved.
    """
    return [CritiqueFinding(**f.as_dict()) for f in recorder.critique()]


@router.post(
    "/advice",
    response_model=list[Recommendation],
    summary="What Kai would suggest, given what it has noticed",
)
def advice(
    recorder: RecorderDep,
    interface: InterfaceDep,
    brain: BrainDep,
    nodes: NodesDep,
    tools: ToolsDep,
    config: ConfigDep,
) -> list[Recommendation]:
    """`specs/phase-4.md` §15, and it stops at "ask Kaiwen".

    A `POST` because it costs a generation, like `/checks/run` - not because it
    changes anything. Nothing here writes, and the response carries no id to
    approve: §16 forbids "Kai thinks something is better -> Kai changes itself",
    and the way that stays forbidden is that there is nothing to press.

    Returns an empty list, without calling the model, when `/critique` found
    nothing. A model asked to find improvements in a system with no measured
    problems will find some, and they will be invented.
    """
    known = nodes.list()
    inventory = Inventory(
        model=brain.model,
        provider=brain.provider,
        nodes=tuple(
            f"{n.name} ({'reachable' if n.present else 'not answering'})" for n in known
        ),
        # Reported by the nodes themselves, deduplicated. A model somebody
        # believes is installed and a model a node listed are different claims.
        models=tuple(sorted({m.name for n in known for m in n.models})),
        tools_enabled=tools.enabled,
        vision_model=config.vision.model,
    )
    found = recorder.critique()

    # Through the interface, not `brain.ask`. `test_no_new_unrouted_caller_
    # appears` caught the first version of this line and was right to: an
    # unrouted call is not recorded as a generation, which would have made the
    # advisor's own model calls invisible to the critique that reads them.
    #
    # `REASONING` and `QUALITY` because this is the nightly pass's situation -
    # nobody is watching a cursor, and reasoning about your own machine is
    # exactly what the slower, stronger model is for.
    def advisor(prompt: str) -> str:
        return interface.text(
            prompt, kind=TaskKind.REASONING, priority=Priority.QUALITY
        )

    return [Recommendation(**r.as_dict()) for r in advise(found, inventory, advisor)]


@router.post("/checks/run", response_model=list[CheckOutcome], summary="Evaluate now")
def evaluate(
    recorder: RecorderDep,
    brain: BrainDep,
    memory: MemoryDep,
    tools: ToolsDep,
    nodes: NodesDep,
    personality: PersonalityDep,
    config: ConfigDep,
    name: str | None = None,
) -> list[CheckOutcome]:
    """Ask Kai whether it still works. Slow: this uses the real model.

    Not a health check. `/health` answers whether the process is up; this
    answers whether the assembled thing still behaves, which takes seconds and
    a live generation.
    """
    parts = {
        "brain": brain,
        "memory": memory,
        "tools": tools,
        "nodes": nodes,
        "personality": personality,
        # `brain-answers-quickly` reads recorded generations rather than making
        # one, and takes its floor from configuration. Both were absent here
        # while `build_context` supplied them, so a check could pass under the
        # scheduler and skip under this endpoint.
        "recorder": recorder,
        "config": config,
    }
    return [_check(c) for c in recorder.evaluate(parts, only=name)]


@router.get("", response_model=Dashboard, summary="Everything, in one place")
def dashboard(
    config: ConfigDep,
    recorder: RecorderDep,
    governor: GovernorDep,
    nodes: NodesDep,
    memory: MemoryDep,
    runs: RunsDep,
    tools: ToolsDep,
) -> Dashboard:
    """The present tense, assembled from the parts that already knew it.

    Deliberately does not probe the nodes. A dashboard that health-checks the
    world on every render turns a dead node into a slow page - the same reason
    `GET /nodes` does not.
    """
    waiting = runs.list(status=RunStatus.AWAITING_APPROVAL, limit=100)
    running = runs.list(status=RunStatus.RUNNING, limit=100)
    stop = governor.stop_state()
    health = recorder.health()
    return Dashboard(
        stopped=stop.active,
        stop_reason=stop.reason,
        checks_failing=health["failing"],
        checks_last_run=health["last_run"],
        failures=[
            CheckFailure(name=f["name"], observed=f["observed"], since=f["since"])
            for f in health["failures"]
        ],
        environment=config.env,
        tools_enabled=tools.enabled,
        memories=memory.count(),
        runs_active=len(running),
        runs_awaiting_approval=len(waiting),
        calls_last_minute=governor.rate(),
        refusals_last_hour=len(
            [e for e in governor.events(limit=500) if e.outcome.value == "refused"]
        ),
        models=[
            ModelUsage(
                model=row["model"],
                calls=row["calls"],
                avg_ms=round(row["avg_ms"], 1) if row["avg_ms"] else None,
                max_ms=round(row["max_ms"], 1) if row["max_ms"] else None,
                tokens=row["tokens"],
                prompt_tokens=row["prompt_tokens"],
                failures=row["failures"],
            )
            for row in recorder.summary(minutes=60)
        ],
        nodes=[
            DashboardNode(
                name=n.name,
                status=n.status.value,
                latency_ms=round(n.latency_ms, 1) if n.latency_ms else None,
                models=len(n.models),
            )
            for n in nodes.list()
        ],
        checks=[_check(c) for c in recorder.latest_checks()],
    )


def _check(result) -> CheckOutcome:
    return CheckOutcome(
        name=result.name,
        verdict=result.verdict.value,
        expected=result.expected,
        observed=result.observed,
        at=result.at,
        duration_ms=round(result.duration_ms, 1) if result.duration_ms else None,
    )
