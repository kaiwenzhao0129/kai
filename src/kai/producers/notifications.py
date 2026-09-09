"""The desktop notification bridge.

Every desktop notification on Linux is a `Notify` call on the session bus. Read
that bus and you have, as exact text, what the machine was already telling its
owner - Discord, Slack, Signal, Steam, mail, calendar, and anything KDE Connect
mirrors from a phone.

**It is not Discord-specific, and that is the entire argument for it.** Building
a Discord integration gets Discord. Building this gets the machine, with no
credentials, no third-party API and no GPU cost.

## Where it has to run

Inside the graphical session, because that is where the session bus is.
Always-on hardware is not the same as always-logged-in: at the login screen
there is no bus and no notifications, and this will sit there reporting nothing
rather than failing in a way anyone notices. Said here because discovering it
later is worse.

## Nothing is forwarded until it is named

The bridge sees every notification on that desktop, including a password
manager's and a bank's. So the allowlist is configuration and **defaults to
empty**: present and inert until a person names what may be forwarded, exactly
as `KAI_SKILLS` gates a skill sitting on the path.

Match app names empirically. Flatpak and Snap applications route through
`org.freedesktop.portal.Notification`, so the name differs from the packaged
version of the same program - `dbus-monitor` first, guess never.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from kai.logging import get_logger

log = get_logger(__name__)

PRODUCER = "notifications"
"""What Kai calls this bridge. Not the app the message came from - that is
`origin`, and it is part of the untrusted payload."""

MATCH_RULE = (
    "type='method_call',interface='org.freedesktop.Notifications',member='Notify',"
    "eavesdrop=true"
)
"""Watching other clients' calls needs eavesdrop, which most desktops allow for
the session bus and some restrict. If nothing ever arrives, this is the first
thing to check."""


@dataclass(frozen=True, slots=True)
class Notification:
    """One desktop notification, as the bus delivered it."""

    app: str
    summary: str
    body: str
    at: datetime

    @property
    def text(self) -> str:
        """Summary and body joined, which is how a person reads it."""
        parts = [p for p in (self.summary.strip(), self.body.strip()) if p]
        return " — ".join(parts)


class Bridge:
    """Forwards allowed notifications to Kai. Sends nothing else, ever."""

    def __init__(
        self,
        url: str,
        token: str | None = None,
        allow: Sequence[str] = (),
        timeout: float = 10.0,
    ) -> None:
        self.url = url.rstrip("/")
        self._token = token
        # Compared lower-cased: desktops are inconsistent about capitalising
        # their own application names, and a rule that fails on `Discord` vs
        # `discord` is a rule that silently forwards nothing.
        self._allow = {name.strip().lower() for name in allow if name.strip()}
        self._timeout = timeout

    @property
    def allows_anything(self) -> bool:
        return bool(self._allow)

    def permitted(self, app: str) -> bool:
        """Whether this application may be forwarded.

        Empty allowlist means nothing is. A bridge that forwards everything by
        default would put a password manager's notifications into a prompt.
        """
        return app.strip().lower() in self._allow

    def forward(self, notification: Notification) -> bool:
        """Post one notification. Returns whether Kai accepted it.

        Never raises. A bridge that dies because the backend restarted is a
        bridge somebody has to remember to restart.
        """
        if not self.permitted(notification.app):
            log.debug("not forwarding a notification from %s", notification.app)
            return False

        payload = {
            "producer": PRODUCER,
            "kind": "notification",
            "origin": notification.app,
            "body": notification.text,
            "at": notification.at.isoformat(),
            # Two identical notifications a minute apart are two events; the
            # timestamp is what keeps them apart.
            "key": f"{notification.app}:{notification.at.timestamp():.0f}:"
            f"{hash(notification.text) & 0xFFFFFFFF:x}",
        }
        request = urllib.request.Request(
            f"{self.url}/events",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self._token}"} if self._token else {}),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return 200 <= response.status < 300
        except urllib.error.HTTPError as exc:
            # 403 is the ordinary answer until somebody adds this producer to
            # KAI_EVENT_PRODUCERS, so it is worth saying plainly rather than
            # logging a status code.
            if exc.code == 403:
                log.warning(
                    "Kai refused this producer. Add %r to KAI_EVENT_PRODUCERS "
                    "and restart the backend.",
                    PRODUCER,
                )
            else:
                log.warning("Kai rejected a notification: HTTP %s", exc.code)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.warning("could not reach Kai at %s: %s", self.url, exc)
        return False


def parse(message: Any) -> Notification | None:
    """Turn a `Notify` call into a `Notification`.

    Kept separate from the bus loop so the interesting half is testable without
    a session bus - the dev VM has no desktop, and a bridge that can only be
    tested by logging into the machine it runs on is a bridge nobody tests.

    The `Notify` signature is (app_name, replaces_id, icon, summary, body,
    actions, hints, timeout).
    """
    try:
        args = list(message.get_args_list())
    except Exception:  # noqa: BLE001 - a malformed call is not our problem
        return None
    if len(args) < 5:
        return None
    app, summary, body = str(args[0]), str(args[3]), str(args[4])
    if not (summary.strip() or body.strip()):
        return None
    return Notification(app=app, summary=summary, body=body, at=datetime.now(UTC))


def listen(bridge: Bridge) -> Iterator[Notification]:  # pragma: no cover - needs a bus
    """Yield notifications from the session bus until interrupted.

    `dbus-python` is imported here rather than at module scope so the rest of
    this file - the parsing, the allowlist, the posting - is importable and
    testable on a machine with no desktop at all.
    """
    try:
        import dbus
        from dbus.mainloop.glib import DBusGMainLoop
    except ImportError:  # pragma: no cover
        raise SystemExit(
            "the notification bridge needs dbus-python: "
            "apt install python3-dbus python3-gi"
        ) from None

    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise SystemExit(
            "no session bus. This must run inside the graphical session - at "
            "the login screen there is no bus and no notifications."
        )

    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    bus.add_match_string(MATCH_RULE)

    queue: list[Notification] = []
    bus.add_message_filter(
        lambda _bus, message: (
            queue.append(n) if (n := parse(message)) is not None else None
        )
    )

    from gi.repository import GLib

    loop = GLib.MainLoop()
    context = loop.get_context()
    while True:
        while context.pending():
            context.iteration(False)
        while queue:
            yield queue.pop(0)
        time.sleep(0.2)


def main() -> None:  # pragma: no cover - a process, not a function
    """Run the bridge. Entry point for `deploy/kai-notifications.service`."""
    from kai.config import load_config
    from kai.logging import configure_logging

    # The bridge is a separate process and loads its own config, which is also
    # how it finds the auth token when the backend is not on loopback.
    config = load_config()
    configure_logging(config)
    # `client_url`, not `url`. One answers "which interface does the server
    # bind", the other "where does a client connect", and they stopped having
    # the same answer when the backend moved to the tailnet - which broke the
    # desktop client the same way. `KAI_BACKEND_URL` still overrides, for a
    # bridge running somewhere the config does not describe.
    url = os.environ.get("KAI_BACKEND_URL", "").strip() or config.backend.client_url
    allow = [
        part
        for part in os.environ.get("KAI_NOTIFY_APPS", "").split(",")
        if part.strip()
    ]
    bridge = Bridge(url, token=config.backend.auth_token, allow=allow)

    if not bridge.allows_anything:
        log.warning(
            "KAI_NOTIFY_APPS is empty, so nothing will be forwarded. Run "
            "`dbus-monitor \"interface='org.freedesktop.Notifications'\"` to see "
            "what your desktop actually calls each application."
        )

    log.info("notification bridge watching the session bus, posting to %s", url)
    for notification in listen(bridge):
        bridge.forward(notification)


if __name__ == "__main__":  # pragma: no cover
    main()
