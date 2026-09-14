"""The console: one page showing what is waiting, and what Kai is doing.

Reads. Nothing here writes. Approving a run goes to `POST /runs/{id}/approve`,
the endpoint that already exists, reaching the orchestrator that already
enforces the permission gate, the confirmation tokens and the audit log. A page
that approved writes by reaching a store directly would be exactly the second
front door `skills` was careful not to build.

## Why every read is guarded

Module 30's argument, applied to a page instead of a reply: a console that
returns 500 because the recorder is unavailable tells you nothing at the moment
you most want to know what is going on. Each source is read independently and a
failure costs that section, not the page.

Specification: `specs/32-console.md`
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from kai import __version__
from kai.backend import console_page
from kai.backend.deps import (
    DeviceDep,
    PlannerDep,
    RecorderDep,
    RunsDep,
)
from kai.backend.routes.observability import dashboard as build_dashboard
from kai.backend.routes.runs import _to_schema as run_schema
from kai.backend.schemas import Dashboard
from kai.logging import get_logger
from kai.memory import Kind as MemoryKind
from kai.orchestrator import ProposalState, RunStatus

log = get_logger(__name__)

router = APIRouter(tags=["console"])

EMPTY = Dashboard(
    stopped=False,
    environment="unknown",
    tools_enabled=False,
    memories=0,
    runs_active=0,
    runs_awaiting_approval=0,
    calls_last_minute=0,
    refusals_last_hour=0,
    models=[],
    nodes=[],
    checks=[],
)
"""What the health section shows when nothing could be read.

Deliberately not `None`. A section that renders as zeroes and "unknown" is
visibly uninformative; one that is missing looks like a page that failed to
finish, and the difference matters when somebody is looking at this *because*
something is wrong.
"""


def _guard(name: str, read, default):
    """One source, or a note that it could not be read.

    Same shape and the same reason as `context.py`: what a store raises when its
    file is gone or its connection is closed is not a fixed set, and the caller
    here is a page with nowhere to put an exception.
    """
    try:
        return read()
    except Exception:  # noqa: BLE001 - see the docstring
        log.exception("console could not read %s; rendering without it", name)
        return default


@router.get(
    "/console",
    response_class=HTMLResponse,
    summary="What is waiting for you",
    responses={200: {"content": {"text/html": {}}}},
)
def console(
    request: Request,
    runs: RunsDep,
    planner: PlannerDep,
    recorder: RecorderDep,
    device: DeviceDep,
) -> HTMLResponse:
    """The page.

    Accepts the diary cookie for reading - see `auth.py`, where `/console` is
    listed - and grants nothing by doing so. Approving still needs the token
    itself, which the page asks for and keeps only for the browser session.
    """
    state = request.app.state
    dash = _guard(
        "dashboard",
        lambda: build_dashboard(
            config=state.config,
            recorder=recorder,
            governor=state.governor,
            nodes=state.nodes,
            memory=state.memory,
            runs=runs,
            tools=state.tools,
        ),
        EMPTY,
    )
    # Held as domain objects first, because the schema deliberately does not
    # carry `token` - exposing it would let anyone who can *read* a run approve
    # it - and the tokens are what the deadline has to be asked about.
    queued_runs = _guard(
        "runs awaiting approval",
        lambda: runs.list(status=RunStatus.AWAITING_APPROVAL, limit=20),
        [],
    )
    # Converted through the route's own function: `conflicts_with` - which of
    # the queued writes aim at the same thing - is computed there rather than
    # stored, and it is exactly what a person needs to notice that the
    # thirteenth write undoes the fourth.
    waiting = [run_schema(run) for run in queued_runs]

    # How long each batch may still be answered for, asked rather than
    # calculated. Pending confirmations live in the tool manager's memory, so a
    # restart discards them and a deadline worked out by arithmetic would be
    # confidently wrong. `None` means gone, whichever way it went.
    #
    # The soonest deadline governs, and one dead token makes the batch dead: a
    # batch is answered once and in full, so an approval that could only carry
    # some of it is not the decision the person is being asked to make.
    remaining: dict[int, float | None] = {}
    for run in queued_runs:
        left = [
            state.tools.answerable_for(p.token)
            for p in run.proposals
            if p.state is ProposalState.QUEUED and p.token
        ]
        alive = [seconds for seconds in left if seconds is not None]
        remaining[run.id] = min(alive) if left and len(alive) == len(left) else None

    # A count, and deliberately not the content. `auth.py` allows the diary
    # cookie to render this page only while what it shows is "status and
    # pending actions, never memories" - and a preference *is* a memory. How
    # many things are waiting is status; what they say is not, so the page
    # fetches those with the real token.
    noticed = _guard(
        "noticed",
        lambda: len(state.memory.observed(kind=MemoryKind.PREFERENCE, limit=50)),
        0,
    )

    # Same rule, one rung up: how many are ready is status, which preference it
    # is and which conversations produced it are memories.
    candidates = _guard("candidates", lambda: len(state.memory.candidates(limit=50)), 0)

    # Reads recorded history; runs no check and no model, so it is cheap enough
    # to render on every page load. Guarded like everything else here: a
    # console that will not render because one view raised is worse than a
    # console missing one section.
    findings = _guard("critique", recorder.critique, [])

    return HTMLResponse(
        console_page.render(
            dashboard=dash,
            awaiting=waiting,
            remaining=remaining,
            running=_guard(
                "runs in flight",
                lambda: runs.list(status=RunStatus.RUNNING, limit=20),
                [],
            ),
            plans=_guard("plans", lambda: planner.list(limit=20), []),
            activity=_guard("device", lambda: device.state.activity, "unknown"),
            version=__version__,
            # Stamped so a page left open all afternoon says when it was true.
            # A console with no time on it is the same hazard as a dashboard
            # showing no failures because nothing has been checked since Tuesday.
            noticed=noticed,
            candidates=candidates,
            findings=findings,
            rendered_at=datetime.now(),
        )
    )
