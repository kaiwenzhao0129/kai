"""Opt-in, user-requested follow-ups on the existing task clock."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from kai.backend.deps import CameraMonitorDep, DeviceDep, MemoryDep, TasksDep
from kai.errors import MemoryNotFoundError
from kai.memory import Kind
from kai.tasks import followup_eligible

router = APIRouter(prefix="/followups", tags=["followups"])


class FollowupRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=300)
    opener: str = Field(min_length=1, max_length=400)
    due_at: datetime
    conversation_id: int | None = None
    memory_id: int | None = Field(default=None, gt=0)


class SettingsRequest(BaseModel):
    enabled: bool
    quiet_start: str = "22:00"
    quiet_end: str = "08:00"
    min_hours: float = Field(default=12, ge=0, le=168)
    activity: Literal["available", "gaming", "editing", "studying", "call"] = (
        "available"
    )
    initiative: Literal["quiet", "visual", "spoken"] = "visual"


class ChoiceRequest(BaseModel):
    choice: Literal["talk", "together", "snooze", "dismiss", "disable"]
    snooze_until: datetime | None = None


def _get(tasks: TasksDep, followup_id: int) -> dict:
    try:
        return tasks.followup(followup_id)
    except KeyError as exc:
        raise HTTPException(404, "follow-up not found") from exc


def _suppress_forgotten(tasks: TasksDep, memory: MemoryDep) -> None:
    for row in tasks.followups():
        if row["state"] not in ("scheduled", "ready", "offered"):
            continue
        source = row["source"]
        obsolete = False
        if source.startswith("conversation:"):
            obsolete = memory.source_forgotten(source)
        elif source.startswith("memory:"):
            try:
                _, raw_id, revision = source.split(":", 2)
                record = memory.get(int(raw_id))
                obsolete = (
                    not record.confirmed or record.updated_at.isoformat() != revision
                )
            except (MemoryNotFoundError, ValueError):
                obsolete = True
        if obsolete:
            tasks.transition_followup(row["id"], row["state"], "disabled")


def _activity(device: DeviceDep, camera_monitor: CameraMonitorDep) -> str:
    """A definite busy PC wins over a manual available choice."""
    if device.state.activity != "idle":
        return device.state.activity
    read = getattr(camera_monitor, "workload_snapshot", None)
    if callable(read):
        signal = read().get("busy")
        if signal is True:
            return "gaming"
        if signal is None and camera_monitor.config.workload_url:
            return "unknown"
    return device.state.activity


@router.get("")
def list_followups(tasks: TasksDep, memory: MemoryDep) -> dict:
    _suppress_forgotten(tasks, memory)
    return {"settings": tasks.followup_settings(), "followups": tasks.followups()}


@router.put("/settings")
def configure(request: SettingsRequest, tasks: TasksDep) -> dict:
    from datetime import time

    try:
        time.fromisoformat(request.quiet_start)
        time.fromisoformat(request.quiet_end)
    except ValueError as exc:
        raise HTTPException(422, "quiet hours must be HH:MM") from exc
    if request.quiet_start == request.quiet_end:
        raise HTTPException(422, "quiet hours cannot span the entire day")
    return tasks.configure_followups(**request.model_dump())


@router.post("", status_code=201)
def create(request: FollowupRequest, tasks: TasksDep, memory: MemoryDep) -> dict:
    if request.due_at.tzinfo is None or request.due_at <= datetime.now(UTC):
        raise HTTPException(422, "due_at must be a future time with timezone")
    if request.memory_id is not None and request.conversation_id is not None:
        raise HTTPException(422, "choose one follow-up source")
    source = "user"
    if request.memory_id is not None:
        try:
            record = memory.get(request.memory_id)
        except MemoryNotFoundError as exc:
            raise HTTPException(404, "saved note not found") from exc
        if not record.confirmed or record.kind not in (Kind.FACT, Kind.PREFERENCE):
            raise HTTPException(409, "confirm this saved note before scheduling")
        source = f"memory:{record.id}:{record.updated_at.isoformat()}"
    if request.conversation_id is not None:
        memory.conversation(request.conversation_id)
        source = f"conversation:{request.conversation_id}"
        if memory.source_forgotten(source):
            raise HTTPException(409, "this conversation was forgotten")
    return tasks.create_followup(
        request.topic, request.reason, request.opener, request.due_at, source=source
    )


@router.post("/claim")
def claim(
    tasks: TasksDep,
    memory: MemoryDep,
    device: DeviceDep,
    camera_monitor: CameraMonitorDep,
) -> dict | None:
    _suppress_forgotten(tasks, memory)
    settings = tasks.followup_settings()
    if (
        not settings["enabled"]
        or settings["activity"] != "available"
        or settings.get("initiative") == "quiet"
    ):
        return None
    now = datetime.now(UTC)
    # The scheduler normally marks this ready. Catch up after a process restart
    # without creating a second task or prompt.
    for row in tasks.followups():
        if row["state"] == "scheduled" and datetime.fromisoformat(row["due_at"]) <= now:
            tasks.ready_followup(row["id"])
    return tasks.claim_followup(
        now=now,
        last_activity=memory.last_activity(),
        device_activity=_activity(device, camera_monitor),
    )


@router.get("/current")
def current(
    tasks: TasksDep,
    memory: MemoryDep,
    device: DeviceDep,
    camera_monitor: CameraMonitorDep,
) -> dict | None:
    _suppress_forgotten(tasks, memory)
    row = tasks.current_followup()
    if row is None:
        return None
    settings = tasks.followup_settings()
    if (
        not settings["enabled"]
        or settings["activity"] != "available"
        or settings.get("initiative") == "quiet"
    ):
        return None
    if not followup_eligible(
        tasks.followup_settings(),
        now=datetime.now(UTC),
        last_activity=memory.last_activity(),
        device_activity=_activity(device, camera_monitor),
        last_offer=None,
    ):
        return None
    return row


@router.post("/{followup_id}/choice")
def choose(
    followup_id: int, request: ChoiceRequest, tasks: TasksDep, memory: MemoryDep
) -> dict:
    _suppress_forgotten(tasks, memory)
    row = _get(tasks, followup_id)
    if request.choice in ("talk", "together"):
        if row["state"] == "accepted":
            return row  # reconnect returns the same conversation
        if not tasks.transition_followup(followup_id, "offered", "accepting"):
            raise HTTPException(409, "follow-up is no longer offered")
        try:
            conversation = memory.start_conversation(f"Follow-up: {row['topic']}")
            memory.add_turn(conversation.id, "assistant", row["opener"])
            tasks.transition_followup(
                followup_id,
                "accepting",
                "accepted",
                conversation_id=conversation.id,
                accepted_choice=request.choice,
            )
        except Exception:
            tasks.transition_followup(followup_id, "accepting", "offered")
            raise
        return _get(tasks, followup_id)
    if row["state"] != "offered":
        if row["state"] in ("scheduled", "dismissed", "disabled"):
            return row  # idempotent reconnect
        raise HTTPException(409, "follow-up is no longer offered")
    until = request.snooze_until
    if request.choice == "snooze" and until is None:
        until = datetime.now(UTC) + timedelta(hours=1)
    try:
        return tasks.choose_followup(followup_id, request.choice, snooze_until=until)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/{followup_id}", status_code=204)
def clear(followup_id: int, tasks: TasksDep) -> None:
    _get(tasks, followup_id)
    tasks.clear_followup(followup_id)
