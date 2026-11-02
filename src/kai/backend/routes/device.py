"""Device state endpoints — what the device is doing, and who is watching.

Three verbs on one fact. `GET /device` answers "what now", `POST /device`
changes it, and `GET /device/stream` is the one that matters: a long-lived feed
that the avatar renderer and the microcontroller both read, so that the gaze on
the screen and the servo turning the head cannot disagree.

Traffic control only. The rules about what a state means, and what a change to
one costs, live in `kai/backend/device.py`.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import threading
import time
from collections.abc import AsyncIterator
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, field_validator

from kai.backend.auth import websocket_authorized
from kai.backend.deps import DeviceDep
from kai.backend.device import HEARTBEAT_SECONDS, MOTIONS, Device
from kai.backend.device_page import render
from kai.backend.schemas import DeviceStateResponse, DeviceUpdate
from kai.logging import get_logger
from kai.memory import Kind

log = get_logger(__name__)

router = APIRouter(prefix="/device", tags=["device"])
_used_webhook_nonces: dict[str, float] = {}
_webhook_nonce_lock = threading.Lock()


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


@router.get("/metrics", summary="Best-effort fleet metrics")
def fleet_metrics(request: Request) -> dict:
    """Best-effort telemetry snapshot; unavailable remote fields remain null."""
    return request.app.state.fleet.snapshot()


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
        audio_output_enabled=update.audio_output_enabled,
        audio_input_enabled=update.audio_input_enabled,
        display_dimming_percent=update.display_dimming_percent,
        audio_output_volume_percent=update.audio_output_volume_percent,
        display_power_on=update.display_power_on,
        attention=update.attention,
        yaw=update.yaw,
        pitch=update.pitch,
    )
    return DeviceStateResponse(**state.as_dict())


class DeviceTrigger(BaseModel):
    """Strict, small command vocabulary for hardware buttons."""

    model_config = ConfigDict(extra="forbid")
    command: Literal[
        "memory_dump",
        "camera_observation",
        "audio_output",
        "audio_input",
        "display_dimming",
        "audio_output_volume",
        "display_power",
    ]
    enabled: bool | None = None
    level: int | None = None


def _local_request(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
        return (
            address.is_loopback
            or address.is_private
            or address in ipaddress.ip_network("100.64.0.0/10")
        )
    except ValueError:
        return False


def _verify_trigger(request: Request, body: bytes) -> None:
    secret = request.app.state.config.backend.device_webhook_secret
    if not secret:
        raise HTTPException(503, "device webhook is not configured")
    if not _local_request(request):
        raise HTTPException(403, "device webhook accepts local network clients only")
    timestamp = request.headers.get("x-kai-timestamp", "")
    nonce = request.headers.get("x-kai-nonce", "")
    signature = request.headers.get("x-kai-signature", "")
    try:
        stamp = int(timestamp)
    except ValueError as exc:
        raise HTTPException(401, "invalid webhook timestamp") from exc
    now = time.time()
    if abs(now - stamp) > 300 or not nonce or len(nonce) > 128:
        raise HTTPException(401, "expired or invalid webhook request")
    expected = hmac.new(
        secret.encode(),
        timestamp.encode() + b"." + nonce.encode() + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(401, "invalid webhook signature")
    with _webhook_nonce_lock:
        for old, seen in list(_used_webhook_nonces.items()):
            if now - seen > 300:
                _used_webhook_nonces.pop(old, None)
        if nonce in _used_webhook_nonces:
            raise HTTPException(409, "webhook request was already used")
        _used_webhook_nonces[nonce] = now


@router.post("/trigger", summary="Accept a signed local hardware command")
async def trigger_device(
    body: DeviceTrigger, request: Request, device: DeviceDep
) -> dict:
    """HMAC-authenticated local commands; no command can select arbitrary code."""
    _verify_trigger(request, await request.body())
    if body.command == "memory_dump":
        status = request.app.state.consolidation_status
        scheduler = request.app.state.scheduler
        if scheduler.is_stopped:
            raise HTTPException(409, "Kai is stopped")
        lock = request.app.state.manual_memory_dump_lock
        with lock:
            if (
                status.snapshot().get("active")
                or status.running
                or request.app.state.manual_memory_dump_pending
            ):
                raise HTTPException(409, "memory consolidation is already running")
            request.app.state.manual_memory_dump_pending = True

        def consolidate_now() -> None:
            try:
                scheduler.invoke_action("consolidate_memory", {"quiet_minutes": 0})
            except Exception:
                log.exception("hardware-triggered memory consolidation failed")
            finally:
                with lock:
                    request.app.state.manual_memory_dump_pending = False

        threading.Thread(
            target=consolidate_now, name="kai-manual-memory-dump", daemon=True
        ).start()
        return {"accepted": True, "command": body.command}
    if body.command == "display_dimming":
        if body.level is None or not 0 <= body.level <= 100:
            raise HTTPException(422, "level must be between 0 and 100")
        device.update(display_dimming_percent=body.level)
        return {"accepted": True, "command": body.command, "level": body.level}
    if body.command == "audio_output_volume":
        if body.level is None or not 0 <= body.level <= 100:
            raise HTTPException(422, "level must be between 0 and 100")
        device.update(audio_output_volume_percent=body.level)
        return {"accepted": True, "command": body.command, "level": body.level}
    if body.command == "display_power":
        if body.enabled is None:
            raise HTTPException(422, "enabled is required for this command")
        device.update(display_power_on=body.enabled)
        return {"accepted": True, "command": body.command, "enabled": body.enabled}
    if body.enabled is None:
        raise HTTPException(422, "enabled is required for this command")
    if body.command == "camera_observation":
        enabled = request.app.state.camera_monitor.set_enabled(body.enabled)
        return {"accepted": True, "command": body.command, "enabled": enabled}
    if body.command == "audio_input":
        device.update(audio_input_enabled=body.enabled)
        return {"accepted": True, "command": body.command, "enabled": body.enabled}
    if not body.enabled:
        voice = getattr(request.app.state, "voice", None)
        interrupt = getattr(voice, "interrupt", None)
        if callable(interrupt):
            interrupt()
        request.app.state.speech_interrupts.cancel("audio_output_muted")
    device.update(audio_output_enabled=body.enabled)
    return {"accepted": True, "command": body.command, "enabled": body.enabled}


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


@router.websocket("/ws")
async def telemetry_socket(websocket: WebSocket) -> None:
    """Push device state and consolidation status over one live WebSocket."""
    config = websocket.app.state.config.backend
    origin = websocket.headers.get("origin")
    host = websocket.headers.get("host", "").lower()
    if origin:
        origin_host = urlsplit(origin).netloc.lower()
        if not host or origin_host != host:
            await websocket.close(code=4403)
            return
    if not websocket_authorized(websocket, config):
        await websocket.close(code=4401)
        return

    await websocket.accept()
    device: Device = websocket.app.state.device
    status = websocket.app.state.consolidation_status
    fleet = websocket.app.state.fleet
    interrupts = websocket.app.state.speech_interrupts
    briefings = websocket.app.state.routine_briefings
    updates: asyncio.Queue[tuple[str, dict[str, Any] | None]] = asyncio.Queue(
        maxsize=16
    )

    async def pump_device() -> None:
        async for state in device.subscribe():
            await updates.put(("device", state.as_dict() if state else None))

    async def pump_status() -> None:
        async for snapshot in status.subscribe():
            await updates.put(("memory_consolidation", snapshot))

    async def pump_fleet() -> None:
        while True:
            snapshot = await asyncio.to_thread(fleet.snapshot)
            await updates.put(("fleet", snapshot))
            await asyncio.sleep(10.0)

    async def pump_interrupts() -> None:
        async for event in interrupts.subscribe():
            await updates.put(("speech_interrupt", event))

    async def pump_briefings() -> None:
        async for briefing in briefings.subscribe():
            await updates.put(("briefing", briefing))

    pumps = [
        asyncio.create_task(pump_device()),
        asyncio.create_task(pump_status()),
        asyncio.create_task(pump_fleet()),
        asyncio.create_task(pump_interrupts()),
        asyncio.create_task(pump_briefings()),
    ]
    current_device: dict | None = None
    current_status: dict | None = None
    current_fleet: dict | None = None
    try:
        while True:
            try:
                name, value = await asyncio.wait_for(updates.get(), timeout=15.0)
            except TimeoutError:
                await websocket.send_json({"type": "heartbeat"})
                continue
            if name == "speech_interrupt":
                await websocket.send_json({"type": "speech_interrupt", **(value or {})})
                continue
            if name == "briefing":
                await websocket.send_json({"type": "briefing", **(value or {})})
                continue
            if name == "device" and value is not None:
                current_device = value
            elif name == "memory_consolidation":
                current_status = value
            elif name == "fleet":
                current_fleet = value
            if (
                current_device is not None
                and current_status is not None
                and current_fleet is not None
            ):
                await websocket.send_json(
                    {
                        "type": "telemetry",
                        "device": current_device,
                        "memory_consolidation": current_status,
                        "fleet": current_fleet,
                    }
                )
    except WebSocketDisconnect:
        pass
    finally:
        for task in pumps:
            task.cancel()
        await asyncio.gather(*pumps, return_exceptions=True)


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
