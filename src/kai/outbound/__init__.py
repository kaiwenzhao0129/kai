"""Outbound - Kai reaching the user.

**This module must not contain** any judgement about whether something is worth
saying. Modules 17, 19 and 20 each declined to build alerting in the same
words - *deciding that something is worth waking somebody for is a policy
question this module does not have the standing to answer* - and this one does
not acquire that standing by being named after the problem.

What decides is a task, which a person wrote. This owns the sending, the
suppressing and the record.

## Nothing here composes a message

`notify` is an **action**, not a tool. A tool is something a model can ask for;
an action is something named in a task a person wrote. That distinction already
exists (`specs/17-tasks.md`) and this is what it is for.

The reason is Module 18. Text written by strangers reaches the model, and after
Module 13 the model can cause actions to happen. If it could also write the
words that arrive on a phone wearing Kai's name, then any Discord message
becomes a way to send the user a convincing lie through the one channel they
have no reason to doubt. Inbound text is quoted; a notification would not be.

So the rule is flat, and everything that composes a notification obeys it: the
wording comes from Kai's own source or from a task's arguments, never from a
generation.

## Recorded before attempted

A row is written, then the send happens, then the row is settled. A store
written only on success cannot tell "Kai never tried" from "Kai tried and the
network was down", and the second is the more useful thing to know at the point
somebody is asking why they were not told.

Specification: `specs/21-outbound.md`
"""

from __future__ import annotations

import builtins
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from kai.config import Config, MemoryConfig, OutboundConfig
from kai.logging import get_logger
from kai.outbound.channels import Channel, build_channels
from kai.outbound.models import (
    MAX_BODY,
    MAX_TITLE,
    RESOLVED_SUFFIX,
    Delivery,
    Notification,
    State,
    fingerprint,
)
from kai.outbound.store import Store

__all__ = [
    "Outbound",
    "Notification",
    "Delivery",
    "State",
    "Channel",
    "build_channels",
    "NAME",
    "SPEC",
]

NAME = "outbound"
SPEC = "specs/21-outbound.md"

log = get_logger(__name__)

RATE_WINDOW = timedelta(hours=1)


class Halting(Protocol):
    """Whatever can stop Kai. `governance.Governor` in practice.

    Injected rather than imported, as every module here injects the thing it
    depends on: outbound must not learn what an audit log is, for the same
    reason memory must not learn what a model is.
    """

    @property
    def stopped(self) -> bool: ...

    def stop_state(self) -> Any: ...


class Outbound:
    """Sends what Kai's own code composed, and remembers that it did."""

    def __init__(
        self,
        store: Store,
        config: OutboundConfig | None = None,
        channels: tuple[Channel, ...] = (),
        governor: Halting | None = None,
    ) -> None:
        self._store = store
        self._config = config if config is not None else OutboundConfig()
        self._channels = channels
        self._governor = governor

    @classmethod
    def from_config(cls, config: Config | MemoryConfig, **kwargs) -> Outbound:
        if isinstance(config, Config):
            kwargs.setdefault("config", config.outbound)
            kwargs.setdefault("channels", build_channels(config.outbound))
            section = config.memory
        else:
            section = config
        return cls(Store(section.path), **kwargs)

    @classmethod
    def in_memory(cls, **kwargs) -> Outbound:
        return cls(Store(":memory:"), **kwargs)

    def close(self) -> None:
        self._store.close()

    # -- what it can do ---------------------------------------------------

    @property
    def channels(self) -> builtins.list[str]:
        return [channel.name for channel in self._channels]

    @property
    def available(self) -> bool:
        """Whether anything is configured to send through.

        False is the default. Kai says nothing unprompted until a person names
        a channel, for the same reason `KAI_EVENT_PRODUCERS` is empty: a door
        that is open before anybody opened it is not a door.
        """
        return bool(self._channels)

    # -- sending ----------------------------------------------------------

    def notify(
        self,
        *,
        title: str,
        body: str = "",
        key: str | None = None,
        deduplicate: bool = True,
    ) -> builtins.list[Delivery]:
        """Try to tell the user one thing. Records whatever happens.

        Never raises for a delivery failure. A channel that is down must not
        take out the task that asked, and the caller is handed the deliveries
        so it can decide for itself what nothing having got through means -
        `backend/actions.py` treats it as a failed task, which is visible at
        `GET /tasks` even when the notification was not.
        """
        title = title.strip()[:MAX_TITLE]
        if not title:
            raise ValueError("a notification needs a title")
        body = body.strip()[:MAX_BODY]
        identity = fingerprint(title, body, key)

        refusal = self._refuse(identity, deduplicate=deduplicate)
        if refusal is not None:
            state, detail = refusal
            log.info("notification %r not sent: %s", title, detail)
            return [self._settled(identity, "", title, body, state, detail)]

        deliveries: builtins.list[Delivery] = []
        for channel in self._channels:
            delivery_id = self._store.open(
                key=identity, channel=channel.name, title=title, body=body
            )
            try:
                detail = channel.send(Notification(title, body, identity))
            except Exception as error:  # noqa: BLE001 - the failure is the record
                detail = f"{type(error).__name__}: {error}"
                self._store.settle(delivery_id, State.FAILED, detail)
                log.warning(
                    "channel %s could not send %r: %s", channel.name, title, detail
                )
            else:
                self._store.settle(delivery_id, State.SENT, detail)
                log.info("notified via %s: %s", channel.name, title)
            stored = self._store.get(delivery_id)
            assert stored is not None
            deliveries.append(stored)
        return deliveries

    def resolve(
        self, *, prefix: str, title: str, body: str = ""
    ) -> builtins.list[Delivery]:
        """Say that something previously reported is over.

        Kai told you every hour that a check was failing and said nothing at all
        when it recovered, so the only signal that it was fixed was the alerts
        stopping - which is indistinguishable from the notifications breaking.
        An alerting channel you cannot tell apart from a silent one is not much
        of a channel.

        Nothing is sent unless something is actually outstanding. A recovery
        notice for a fault that was never reported is noise, and a system that
        greets you every half hour to say it is still fine is one you stop
        reading.

        `prefix` rather than an exact key because the thing being resolved may
        have changed while it was broken: the self-check keys on *which* checks
        are failing, so one failure becoming two changes the key. What has to be
        resolved is whichever notification was last actually sent.

        Deduplication is switched off for the send. The guard here is stronger
        and more specific - a resolution goes out only when it is newer than the
        alert it answers - and the hour-long window would otherwise swallow the
        second recovery in a fault that came back quickly.
        """
        outstanding = self._store.last_sent_with_prefix(prefix)
        if outstanding is None:
            return []

        settled = f"{outstanding.key}{RESOLVED_SUFFIX}"
        already = self._store.last_sent(settled)
        if already is not None and already.created_at >= outstanding.created_at:
            return []

        log.info("notifying that %r is resolved", outstanding.title)
        return self.notify(title=title, body=body, key=settled, deduplicate=False)

    # -- reading ----------------------------------------------------------

    def get(self, delivery_id: int) -> Delivery | None:
        return self._store.get(delivery_id)

    def history(self, **criteria) -> builtins.list[Delivery]:
        return self._store.list(**criteria)

    @property
    def count(self) -> int:
        return self._store.count()

    # -- refusals ---------------------------------------------------------

    def _refuse(
        self, identity: str, *, deduplicate: bool = True
    ) -> tuple[State, str] | None:
        """Everything that stops a notification before a channel sees it.

        Order is load-bearing. The stop switch comes first because a halted Kai
        that keeps messaging is not halted. Deduplication comes before the
        hourly limit so that a repeating alert does not spend the budget a
        different, newer one will need.
        """
        governor = self._governor
        if governor is not None and governor.stopped:
            state = governor.stop_state()
            reason = f": {state.reason}" if state.reason else ""
            return State.REFUSED, f"Kai is stopped{reason} and is not sending"

        window = self._config.dedup_minutes
        if deduplicate and window > 0:
            previous = self._store.last_sent(identity)
            if (
                previous is not None
                and previous.created_at >= datetime.now(UTC) - timedelta(minutes=window)
                and not self._resolved_since(identity, previous)
            ):
                return (
                    State.SUPPRESSED,
                    f"the same notification was sent at "
                    f"{previous.created_at.astimezone():%H:%M} and the "
                    f"deduplication window is {window:g} minutes",
                )

        if not self._channels:
            return (
                State.REFUSED,
                "no outbound channel is configured; set KAI_OUTBOUND_CHANNELS",
            )

        limit = self._config.per_hour
        if limit and self._store.sent_since(datetime.now(UTC) - RATE_WINDOW) >= limit:
            return (
                State.REFUSED,
                f"{limit} notifications already sent this hour; the rest are "
                "being dropped rather than trained into background noise",
            )
        return None

    def _resolved_since(self, identity: str, alert: Delivery) -> bool:
        """Whether this notification was declared over after it was last sent.

        Deduplication suppresses the *repetition* of something still true. Once
        a fault has been reported as resolved, the same fault happening again is
        news rather than more of the same, and holding it for the rest of the
        window would hide a flapping failure behind the report that it had
        stopped.
        """
        resolved = self._store.last_sent(f"{identity}{RESOLVED_SUFFIX}")
        return resolved is not None and resolved.created_at >= alert.created_at

    def _settled(
        self, key: str, channel: str, title: str, body: str, state: State, detail: str
    ) -> Delivery:
        """Record an outcome that was decided before any channel was involved."""
        delivery_id = self._store.open(key=key, channel=channel, title=title, body=body)
        self._store.settle(delivery_id, state, detail)
        stored = self._store.get(delivery_id)
        assert stored is not None
        return stored
