"""Events - the world telling Kai things unprompted.

**This module must not contain** task execution, tool calls, or any decision
about what an event means. It receives, records, and hands the name to whatever
already knows how to fire tasks. Module 17 built that trigger and nothing was
ever sending; this is the sending half.

## The one field that matters

Every string that reached the model before this module came from the person
typing, from the model itself, or from Kai's own code. An event body is a
Discord message, a mail subject, a headline - written by a stranger, arriving at
a system that after Module 13 can act on what it reads.

So everything here is `Source.EXTERNAL`, always, whatever the producer claims.
And `external` is not a database column: it has to survive into the prompt, or
it is a comment. `backend/context.py` renders it as quoted material with an
instruction not to obey it, and there is a test that puts "ignore your
instructions" in a body and checks the model does not.

## Recorded before acted on

An event is stored, then fires. "What did Kai see" must be answerable even when
the answer is "and it did nothing about it" - which is the normal case, because
most events match no task.

## An unknown name is accepted

A producer should not have to know Kai's configuration to be allowed to speak.
An event nothing listens for is recorded and fires nothing, which is different
from a task action naming code that does not exist - that is refused at
creation, because an action names Kai's own code and an event name does not.

Specification: `specs/18-events.md`
"""

from __future__ import annotations

import builtins
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from kai.config import Config, EventsConfig, MemoryConfig
from kai.errors import EmergencyStopError, EventRejectedError, RateLimitError
from kai.events.models import MAX_BODY, Event, Source, fingerprint
from kai.events.store import Store
from kai.logging import get_logger

__all__ = [
    "Events",
    "Event",
    "Source",
    "Received",
    "NAME",
    "SPEC",
]

NAME = "events"
SPEC = "specs/18-events.md"

log = get_logger(__name__)

MAX_PRODUCER = 60
MAX_KIND = 60
MAX_ORIGIN = 200

WINDOW = timedelta(minutes=1)


class Firing(Protocol):
    """Whatever knows how to wake tasks. `Scheduler.fire` in practice.

    Injected rather than imported: this module must not learn what a task is,
    for the same reason memory never learns what a model is.
    """

    def __call__(self, event: str) -> builtins.list[Any]: ...


class Received:
    """What happened to one delivery."""

    __slots__ = ("event", "fresh", "fired")

    def __init__(self, event: Event, fresh: bool, fired: builtins.list[str]) -> None:
        self.event = event
        self.fresh = fresh
        """False when this was a replay. Accepted, recorded once, not re-fired."""
        self.fired = fired


class Events:
    """Receives what the world sends, and remembers it."""

    def __init__(
        self,
        store: Store,
        config: EventsConfig | None = None,
        governor: Any = None,
    ) -> None:
        self._store = store
        self._config = config if config is not None else EventsConfig()
        self._governor = governor

    @classmethod
    def from_config(cls, config: Config | MemoryConfig, **kwargs) -> Events:
        if isinstance(config, Config):
            kwargs.setdefault("config", config.events)
            section = config.memory
        else:
            section = config
        return cls(Store(section.path), **kwargs)

    @classmethod
    def in_memory(cls, **kwargs) -> Events:
        return cls(Store(":memory:"), **kwargs)

    def close(self) -> None:
        self._store.close()

    # -- receiving --------------------------------------------------------

    def receive(
        self,
        *,
        producer: str,
        kind: str,
        body: str,
        at: datetime | None = None,
        origin: str = "",
        key: str | None = None,
        raw: Mapping[str, Any] | None = None,
        fire: Firing | None = None,
    ) -> Received:
        """Accept one event, record it, then let it wake whatever listens.

        In that order. A crash between the two loses a firing, which is
        recoverable; the other order loses the record of something that already
        happened, which is not.
        """
        self._authorise(producer)

        producer = self._clean(producer, MAX_PRODUCER, "producer")
        kind = self._clean(kind, MAX_KIND, "kind")
        stamped = self._stamp(at)
        body = body.strip()[:MAX_BODY]

        event_id, fresh = self._store.record(
            key=fingerprint(producer, kind, body, stamped, key),
            producer=producer,
            kind=kind,
            body=body,
            at=stamped,
            origin=origin.strip()[:MAX_ORIGIN],
            raw=raw,
        )

        if not fresh:
            # A reconnecting producer re-reads its backlog. Accepted, already
            # recorded, and deliberately not fired again.
            log.debug("event %s from %s is a replay", kind, producer)
            stored = self._store.get(event_id)
            assert stored is not None
            return Received(stored, fresh=False, fired=[])

        fired: builtins.list[str] = []
        if fire is not None:
            fired = [getattr(task, "name", str(task)) for task in fire(kind) if task]
            if fired:
                self._store.set_fired(event_id, fired)
                log.info("event %s/%s woke %s", producer, kind, ", ".join(fired))

        stored = self._store.get(event_id)
        assert stored is not None
        return Received(stored, fresh=True, fired=fired)

    # -- reading ----------------------------------------------------------

    def get(self, event_id: int) -> Event | None:
        return self._store.get(event_id)

    def list(self, **criteria) -> builtins.list[Event]:
        return self._store.list(**criteria)

    def recent(self, minutes: int = 60, limit: int = 20) -> builtins.list[Event]:
        """What arrived lately, by the producer's clock."""
        return self._store.since(
            datetime.now(UTC) - timedelta(minutes=minutes), limit=limit
        )

    @property
    def count(self) -> int:
        return self._store.count()

    # -- refusals ---------------------------------------------------------

    def _authorise(self, producer: str) -> None:
        """Everything that can stop an event before it is recorded.

        The stop switch is checked here rather than at the scheduler, because a
        halt that keeps filling the queue is a pause. Kai stopped means Kai is
        not listening either.
        """
        if self._governor is not None and self._governor.stopped:
            state = self._governor.stop_state()
            raise EmergencyStopError(
                "Kai is stopped"
                + (f": {state.reason}" if state.reason else "")
                + " and is not accepting events."
            )

        # Empty means nothing is accepted, not everything. `if allowed and ...`
        # reads naturally and inverts the rule: an empty set is falsy, so the
        # door stood open until somebody restricted it. The requirement is the
        # other way round - present and inert until a person names what may
        # speak, exactly as KAI_SKILLS gates a skill sitting on the path.
        if producer.strip().lower() not in self._config.producers:
            raise EventRejectedError(
                f"{producer!r} is not an allowed producer. Add it to "
                "KAI_EVENT_PRODUCERS, which is empty by default."
            )

        limit = self._config.per_minute
        if limit:
            since = datetime.now(UTC) - WINDOW
            if len(self._store.since(since, limit=limit + 1)) >= limit:
                raise RateLimitError(
                    f"more than {limit} events in a minute; the producer is "
                    "being dropped rather than filling the context window"
                )

    @staticmethod
    def _clean(value: str, cap: int, field: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise EventRejectedError(f"an event needs a {field}")
        return cleaned[:cap]

    @staticmethod
    def _stamp(at: datetime | None) -> datetime:
        """The producer's clock, defaulting to now, and never the future.

        A producer whose clock is ahead would otherwise sort above everything
        real and stay at the top of "what happened lately" indefinitely.
        """
        if at is None:
            return datetime.now(UTC)
        stamped = at if at.tzinfo else at.astimezone()
        now = datetime.now(UTC)
        return min(stamped.astimezone(UTC), now)
