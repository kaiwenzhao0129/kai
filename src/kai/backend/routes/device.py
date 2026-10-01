"""Device state endpoints — what the device is doing, and who is watching.

Three verbs on one fact. `GET /device` answers "what now", `POST /device`
changes it, and `GET /device/stream` is the one that matters: a long-lived feed
that the avatar renderer and the microcontroller both read, so that the gaze on
the screen and the servo turning the head cannot disagree.

Traffic control only. The rules about what a state means, and what a change to
one costs, live in `kai/backend/device.py`.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, field_validator

from kai.backend.deps import DeviceDep
from kai.backend.device import HEARTBEAT_SECONDS, MOTIONS, Device
from kai.backend.device_page import render
from kai.backend.schemas import DeviceStateResponse, DeviceUpdate
from kai.logging import get_logger
from kai.memory import Kind

log = get_logger(__name__)

router = APIRouter(prefix="/device", tags=["device"])


def _frame(event: str, data: dict) -> str:
    """One Server-Sent Events frame."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _events(
    device: Device, *, heartbeat: float = HEARTBEAT_SECONDS
) -> AsyncIterator[str]:
    """The stream: current state first, then every change, with heartbeats.

    The first frame is what is true now rather than the next thing to happen. A
    renderer that connects mid-conversation must not sit blank waiting for
    something to change - it has a face to draw immediately.

    A heartbeat exists so a dead connection is found by this write failing,
    rather than by a silence that looks exactly like a device with nothing to
    say.

    **It is a named event rather than an SSE comment**, changed 2026-09-17.
    A comment keeps the socket warm and is invisible to `EventSource`, which
    hides comments from JavaScript - so it detected a dead *client* and left a
    dead *server* undetectable. A renderer watching a stream held open by
    something in the middle sat showing a cheerful face for a machine that had
    stopped existing, which is the same fault as a media server reporting
    healthy with its library unmounted. Clients that do not listen for
    `heartbeat` ignore it exactly as they ignored the comment.
    """
    async for state in device.subscribe(heartbeat=heartbeat):
        if state is None:
            yield _frame("heartbeat", {})
        else:
            yield _frame("state", state.as_dict())


@router.get("", response_model=DeviceStateResponse, summary="What the device is doing")
def get_device(device: DeviceDep) -> DeviceStateResponse:
    return DeviceStateResponse(**device.state.as_dict())


@router.get("/said", summary="The last thing Kai said unprompted")
def said(request: Request) -> dict:
    """Newest line from the `speak_up` action, or `{}` if there has been none
    since the backend started. The device stream's `said` says when to ask."""
    lines = getattr(request.app.state, "said", None)
    latest = lines.latest() if lines is not None else None
    return latest.as_dict() if latest is not None else {}


@router.post(
    "",
    response_model=DeviceStateResponse,
    summary="Change what the device is doing",
    responses={422: {"description": "Unknown activity, emotion or attention"}},
)
def post_device(update: DeviceUpdate, device: DeviceDep) -> DeviceStateResponse:
    """Change some fields, leaving the rest alone.

    Partial because the writers are partial: the face tracker knows where you
    are looking and nothing about emotion, and the voice loop knows it started
    listening and nothing about gaze. Requiring a whole object would mean every
    writer having to read first, and two writers racing to overwrite each other
    with stale fields.
    """
    state = device.update(
        activity=update.activity,
        emotion=update.emotion,
        attention=update.attention,
        yaw=update.yaw,
        pitch=update.pitch,
    )
    return DeviceStateResponse(**state.as_dict())


class Touch(BaseModel):
    where: Literal["head"] = "head"


class Motion(BaseModel):
    motion: str

    @field_validator("motion")
    @classmethod
    def _known(cls, value: str) -> str:
        # From the one list, so a new gesture is never a 422 here (a Literal
        # copy of it was, the moment the hands were added).
        if value not in MOTIONS:
            raise ValueError(f"motion must be one of {list(MOTIONS)}")
        return value


PAT_MEMORY_EVERY = 60.0
"""Seconds between writes of the pat memory. The memory is one line that is
bumped, not one per pat, and writing it embeds it - not worth doing per click."""


@router.post("/touch", summary="She was touched - a pat on the head")
def touch(body: Touch, request: Request, device: DeviceDep) -> dict:
    """The page's raycast hit her head (Phase 6). No words are involved: she
    feels happy, her face shows it, her next turn knows it happened, and it is
    remembered as one line that each pat refreshes."""
    state = request.app.state
    config = state.config
    who = config.backend.pinned[0] if config.backend.pinned else "Someone"
    touches = state.touches
    if not touches.touch(body.where, who):
        return {"felt": False, "emotion": device.state.emotion}
    mood = getattr(state, "mood", None)
    if mood is not None:
        mood.felt("happy")
    device.update(emotion="happy")
    now = time.time()
    if now - getattr(state, "pat_written", 0.0) >= PAT_MEMORY_EVERY:
        state.pat_written = now
        try:
            state.memory.store(
                f"{who} pats my {body.where} sometimes, without saying anything. "
                "I like it.",
                kind=Kind.FACT,
                source="touch",
            )
        except Exception:
            # Never worth failing a pat for: the feeling already happened.
            log.warning("could not remember the pat", exc_info=True)
    return {"felt": True, "emotion": "happy"}


@router.put("/motion", response_model=DeviceStateResponse, summary="Move her")
def move(body: Motion, device: DeviceDep) -> DeviceStateResponse:
    """Ask her body to do something: the wardrobe panel's Move buttons. The
    same thing a movement marker in one of her replies does."""
    return DeviceStateResponse(**device.update(motion=body.motion).as_dict())


@router.get(
    "/stream",
    summary="Watch the device state",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def stream_device(device: DeviceDep) -> StreamingResponse:
    """Server-sent events: one `state` frame now, then one per change.

    This is the bus. Everything that expresses the device - the avatar, the LED
    ring, the servos - reads from here, so they render one fact rather than
    three opinions. A consumer that polls `GET /device` instead will drift, and
    drift is what makes a device read as a box of parts.
    """
    return StreamingResponse(
        _events(device),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # Tell any reverse proxy not to buffer, which would defeat the
            # entire point by delivering everything at the end.
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/view",
    summary="Watch the device state in a browser",
    response_class=HTMLResponse,
    include_in_schema=False,
)
def device_view() -> HTMLResponse:
    """A page that subscribes to the stream and draws what it says.

    Not the avatar - it draws no character and will not ship on the device. It
    is here because the bus argues that state nobody can see is unusable, and
    that argument applies to the bus itself; and because it is the only thing
    that exercises `/device/stream` over real HTTP, which the tests cannot.
    """
    return HTMLResponse(render())
