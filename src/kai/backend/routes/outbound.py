"""The outbound door.

Read-only, plus one deliberate exception. `GET /outbound` answers "what has Kai
tried to tell me", including the attempts that failed and the ones it
suppressed - which is the whole point of the module and the reason the store
records an intention before acting on it.

`POST /outbound/test` sends one notification with fixed wording. It exists
because the first time anybody finds out whether their ntfy topic is right
should not be the night something breaks. It is the only endpoint in Kai that
sends anything outward, it takes no message, and what it says is a literal in
this file - so it cannot be turned into a way to put arbitrary text in front of
somebody through a channel they trust.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Query

from kai.backend.deps import OutboundDep
from kai.backend.schemas import DeliveryRecord, OutboundStatus, TestNotification
from kai.outbound import Delivery, State

router = APIRouter(prefix="/outbound", tags=["outbound"])

TEST_TITLE = "Kai test notification"
TEST_BODY = (
    "If you are reading this, Kai can reach you. Nothing is wrong; "
    "somebody asked it to prove the channel works."
)


def _to_schema(delivery: Delivery) -> DeliveryRecord:
    return DeliveryRecord(
        id=delivery.id,
        key=delivery.key,
        channel=delivery.channel,
        title=delivery.title,
        body=delivery.body,
        state=delivery.state.value,
        detail=delivery.detail,
        created_at=delivery.created_at,
        settled_at=delivery.settled_at,
    )


@router.get(
    "", response_model=list[DeliveryRecord], summary="What Kai has tried to say"
)
def index(
    outbound: OutboundDep,
    state: State | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[DeliveryRecord]:
    """Newest first. Includes failures, suppressions and refusals."""
    return [
        _to_schema(delivery) for delivery in outbound.history(state=state, limit=limit)
    ]


@router.get("/status", response_model=OutboundStatus, summary="Can Kai reach you")
def status(outbound: OutboundDep) -> OutboundStatus:
    """`available: false` is the default, and means Kai will say nothing
    unprompted however badly things are going."""
    return OutboundStatus(
        available=outbound.available,
        channels=outbound.channels,
        delivered=len(outbound.history(state=State.SENT, limit=1000)),
    )


@router.post(
    "/test", response_model=TestNotification, summary="Prove the channel works"
)
def test(outbound: OutboundDep) -> TestNotification:
    """Send one notification with wording fixed in the source.

    Deliberately takes no request body. An endpoint that sent arbitrary text
    would be a way to reach the user with words Kai did not write, which is the
    exact thing `specs/21-outbound.md` is about - and the only question worth
    answering here is whether the pipe is connected.
    """
    # A fresh key every time, so this route alone is exempt from
    # deduplication. Somebody pressing it twice is asking twice, which is not
    # the repetition the window exists to absorb - and finding out your topic
    # works should never depend on when you last checked.
    stamped = f"{TEST_BODY} ({datetime.now().astimezone():%Y-%m-%d %H:%M:%S %Z})"
    deliveries = outbound.notify(
        title=TEST_TITLE, body=stamped, key=f"outbound-test:{uuid4().hex}"
    )
    return TestNotification(
        sent=[d.channel for d in deliveries if d.delivered],
        deliveries=[_to_schema(d) for d in deliveries],
    )
