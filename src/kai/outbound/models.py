"""A notification, and what became of it.

Two types, and the split between them is the whole design. A `Notification` is
what Kai wants to say. A `Delivery` is one attempt to say it down one channel,
written before the attempt and updated after - so "did Kai tell me" has an
answer even when the answer is "it tried, and the network was down".
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

MAX_TITLE = 120
"""A phone shows about forty characters of it. Anything past this is a body
that has been put in the wrong field."""

MAX_BODY = 2000

RESOLVED_SUFFIX = ":resolved"
"""What a recovery notification's key is built from.

`<the key that alerted>:resolved`, so the two are joinable and a resolution can
be told apart from the thing it resolves without another column. It also means
"has this already been resolved" is a lookup rather than a flag somebody has to
remember to clear.
"""


class State(StrEnum):
    """What happened to one delivery."""

    PENDING = "pending"
    """Written down, not yet attempted. A row left in this state is a crash
    between the record and the send, which is exactly what recording first is
    for."""

    SENT = "sent"
    FAILED = "failed"
    """The channel raised. Nobody was told, and the row says so."""

    SUPPRESSED = "suppressed"
    """A duplicate inside the deduplication window. Recorded rather than
    dropped: forty-eight identical alerts and one alert repeated forty-eight
    times are the same problem, and only one of them is visible if the
    suppressions are silent."""

    REFUSED = "refused"
    """Never offered to a channel - Kai is stopped, the hourly limit is spent,
    or nothing is configured to send through."""


@dataclass(frozen=True, slots=True)
class Notification:
    """Something Kai wants to tell the user.

    Composed by Kai's own code from Kai's own state, never by a model. See
    `specs/21-outbound.md`; the short version is that a message arriving on a
    phone wearing Kai's name must not be writable by anything that got into the
    context window.
    """

    title: str
    body: str
    key: str
    """What makes two notifications "the same one" for deduplication."""


@dataclass(frozen=True, slots=True)
class Delivery:
    """One attempt to say one thing down one channel."""

    id: int
    key: str
    channel: str
    """Empty for an outcome decided before any channel was consulted -
    suppressed, refused, nothing configured. There was no channel; saying
    `log` would be a lie about where it went."""

    title: str
    body: str
    state: State
    detail: str
    """What the channel said, or why it did not go. For a person reading the
    history at three in the morning."""

    created_at: datetime
    settled_at: datetime | None

    @property
    def delivered(self) -> bool:
        return self.state is State.SENT


def fingerprint(title: str, body: str, given: str | None = None) -> str:
    """The deduplication key for a notification.

    Derived from the wording, unless the caller supplies its own. That default
    has a useful property for the case this module was built for: a self-check
    notification names the checks that are failing, so the same failure
    continuing is suppressed, and a *second* check starting to fail changes the
    body and gets through. Keying on the task instead would have hidden it.
    """
    if given:
        return given.strip()[:120]
    payload = f"{title}|{body}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]
