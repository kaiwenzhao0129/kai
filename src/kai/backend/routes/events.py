"""The inbound door.

`POST /events` is the only endpoint in Kai that accepts text written by somebody
who is not the user. Everything about it follows from that:

- the producer must be named in configuration, which defaults to empty
- the body is recorded before anything acts on it
- the emergency stop refuses ingestion, not just execution
- what it fires is `on_event` tasks, which already queue their writes for a
  person; there is no new execution path and no second permission gate

A producer is **not** a skill. A skill is loaded into this process and trusted,
which is why enabling one requires a human naming it. A producer is an ordinary
HTTP client that Kai does not trust at all, and the boundary is this endpoint
rather than an import.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from kai.backend.deps import EventsDep, SchedulerDep
from kai.backend.schemas import EventRecord, EventResponse, IncomingEvent
from kai.errors import EventNotFoundError

router = APIRouter(prefix="/events", tags=["events"])


def _to_schema(event) -> EventRecord:
    return EventRecord(
        id=event.id,
        producer=event.producer,
        kind=event.kind,
        origin=event.origin,
        body=event.body,
        at=event.at,
        received_at=event.received_at,
        source=event.source.value,
        fired=list(event.fired),
    )


@router.post("", response_model=EventResponse, summary="Tell Kai something")
def receive(
    request: IncomingEvent, events: EventsDep, scheduler: SchedulerDep
) -> EventResponse:
    """Accept one event.

    An unknown `kind` is accepted and fires nothing. A producer should not need
    to know Kai's configuration to be allowed to speak - unlike a task action,
    which names Kai's own code and is refused at creation.
    """
    received = events.receive(
        producer=request.producer,
        kind=request.kind,
        body=request.body,
        at=request.at,
        origin=request.origin,
        key=request.key,
        raw=request.model_dump(mode="json"),
        fire=scheduler.fire,
    )
    return EventResponse(
        event=_to_schema(received.event),
        accepted=True,
        fresh=received.fresh,
        fired=received.fired,
    )


@router.get("", response_model=list[EventRecord], summary="What Kai has been told")
def index(
    events: EventsDep,
    producer: str | None = None,
    kind: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[EventRecord]:
    """Newest first by the producer's own clock.

    Answerable even when nothing acted on any of it, which is the normal case.
    """
    return [
        _to_schema(event)
        for event in events.list(producer=producer, kind=kind, limit=limit)
    ]


@router.get("/{event_id}", response_model=EventRecord)
def show(event_id: int, events: EventsDep) -> EventRecord:
    found = events.get(event_id)
    if found is None:
        raise EventNotFoundError(f"no event with id {event_id}")
    return _to_schema(found)
