"""Events, and where they came from.

The whole module turns on one field. `source` is `external` and stays
`external`: an event body is a Discord message, a mail subject, a headline -
written by somebody who is not the user, arriving at a system that can act on
what it reads.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

MAX_BODY = 4000
"""How much of a body is kept.

A notification is a line or two; anything at this length is a producer sending
a document, and a body large enough to fill a context window on its own is the
failure this bounds rather than trusts.
"""


class Source(StrEnum):
    """Who wrote this. Deliberately the same vocabulary as `knowledge.Source`.

    Two modules naming the same idea differently is how a provenance field
    quietly stops being comparable across a join.
    """

    EXTERNAL = "external"
    """Nobody in this project wrote it, and it may be hostile.

    The only value this module ever produces. A producer asserting anything else
    is asserting something it cannot know.
    """


@dataclass(frozen=True, slots=True)
class Event:
    """Something the world told Kai, unprompted."""

    id: int
    producer: str
    """Which bridge delivered it - `notifications`, not `Discord`. The thing
    Kai has a relationship with, not the thing the message came from."""

    kind: str
    """The event name. Fires `on_event` tasks that match it, if any exist."""

    body: str
    at: datetime
    """The producer's own timestamp, not the arrival time. A machine that slept
    for six hours delivers a backlog on waking, and stamping that backlog `now`
    makes the day unreadable."""

    received_at: datetime
    key: str
    """Idempotency. A reconnecting producer replays; replay must not become
    repetition."""

    origin: str = ""
    """Who the producer says wrote it - an app name, a sender. Recorded and
    never believed: it is part of the untrusted payload, not a second
    provenance."""

    raw: dict[str, Any] = field(default_factory=dict)
    """The payload as received, for answering "what did it actually send"."""

    fired: tuple[str, ...] = ()
    """Names of the tasks this woke, if any."""

    source: Source = Source.EXTERNAL

    def summarise(self) -> str:
        """One line, for a prompt or a log. Never rendered bare - see
        `backend/context.py`, which is what wraps it as quoted material."""
        who = f"{self.origin}: " if self.origin else ""
        return f"[{self.producer}/{self.kind}] {who}{self.body}"


def fingerprint(
    producer: str, kind: str, body: str, at: datetime, given: str | None = None
) -> str:
    """The idempotency key for an event.

    A producer that supplies its own key gets to use it - a message id is a
    better answer than anything derivable here. Without one, the same producer
    sending the same body at the same instant is treated as a replay, which is
    the common case for a bridge that reconnects and re-reads its backlog.

    Deliberately includes the timestamp: two identical notifications a minute
    apart are two events, and collapsing them would lose the second.
    """
    if given:
        return f"{producer}:{given}"
    payload = f"{producer}|{kind}|{at.isoformat()}|{body}"
    return f"{producer}:{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:32]}"
