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
from kai.orchestrator import RunStatus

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
    return HTMLResponse(
        console_page.render(
            dashboard=dash,
            awaiting=_guard(
                "runs awaiting approval",
                # Through the route's own converter, not the domain objects.
                # `conflicts_with` - which of the queued writes aim at the same
                # thing - is computed there rather than stored, and it is
                # exactly what a person needs to notice that the thirteenth
                # write undoes the fourth. Rendering the domain object instead
                # would silently drop it, which is how this was found.
                lambda: [
                    run_schema(run)
                    for run in runs.list(status=RunStatus.AWAITING_APPROVAL, limit=20)
                ],
                [],
            ),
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
            rendered_at=datetime.now(),
        )
    )
