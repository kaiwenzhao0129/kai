"""The companion's own door.

Separate from `/device` on purpose. The device router owns the *bus* - the state
and the stream every expression reads from - and this owns one expression of it.
Putting the face behind `/device` would suggest the bus exists to serve a web
page, when the argument in `backend/device.py` is the other way round: there is
one state, and an avatar, an LED ring and a servo are all equal consumers.

Specification: `specs/35-companion-controller.md`
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from kai.backend.companion_page import render
from kai.backend.home_page import render as render_home

router = APIRouter(tags=["companion"])


@router.get(
    "/companion",
    summary="Kai, with a face",
    response_class=HTMLResponse,
    include_in_schema=False,
)
def companion_view() -> HTMLResponse:
    """A placeholder renderer, and deliberately a replaceable one.

    `specs/phase-5.md` step 6 asks for the behaviour before the geometry: prove
    that internal state reaches something drawn, in 2D, before anyone models a
    character. What survives the eventual 3D replacement is the seam - this page
    draws `Pose` and decides nothing.
    """
    return HTMLResponse(render())


@router.get(
    "/",
    summary="Kai",
    response_class=HTMLResponse,
    include_in_schema=False,
)
def home() -> HTMLResponse:
    """One page: the face, the conversation, and what Kai is waiting on.

    `specs/phase-5.md` §22 asks for the companion to be part of Kai rather than
    a separate application, and three links is three applications. This composes
    the existing surfaces rather than replacing them - same face, same stream,
    same endpoints - so `/chat`, `/companion` and `/console` still work alone.
    """
    return HTMLResponse(render_home())
