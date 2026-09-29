"""The ways Kai can reach a person.

A channel is deliberately tiny: a name, and a `send` that either returns a line
saying what happened or raises. Everything else - deduplication, rate limiting,
the stop switch, the record - happens above it, so adding a channel is adding a
transport and never a policy.

## Two of them

`log` needs nothing and reaches nobody who is not already looking at the
machine. It exists so the module is usable and testable without a service, and
so a notification that could not go anywhere else still leaves a mark somewhere
a person will eventually read.

`ntfy` is the one that reaches a phone. It is HTTP and a topic name, with no
account, no API key and a server you can run yourself - which is why it is here
rather than mail, whose credentials Kai would have to hold to send anything at
all.

`webhook` (2026-09-29) hands the notification to an automation tool the owner
runs - n8n, Home Assistant, a desktop listener - as signed JSON, and leaves
what happens next to it.

## What leaves the machine

Everything in the notification. On `ntfy.sh` that means the title and body of
every alert cross a third party's server, and a topic is a password in the
shape of a URL - anybody who knows it can read the topic. `docs/outbound.md`
says so plainly, and `KAI_NTFY_SERVER` points at a self-hosted one for people
who would rather it did not.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol

from kai.config import OutboundConfig
from kai.errors import ConfigError, NotificationError
from kai.logging import get_logger
from kai.outbound.models import Notification

log = get_logger(__name__)

TIMEOUT = 10.0
"""Short on purpose. A notification is worth ten seconds; a scheduler thread
blocked on a dead host is worth none, and the retry is the next occurrence."""


class Channel(Protocol):
    """Somewhere a notification can go."""

    name: str

    def send(self, notification: Notification) -> str:
        """Deliver it, or raise. Returns one line describing what happened."""
        ...


class LogChannel:
    """Writes the notification to Kai's own log, at WARNING.

    Not a placeholder. When every other channel fails this is the one that
    still holds the text of what Kai was trying to say, and `journalctl -u
    kai-backend` is a real answer to "what did it try to tell me while I was
    away".
    """

    name = "log"

    def send(self, notification: Notification) -> str:
        log.warning(
            "NOTIFY %s%s",
            notification.title,
            f" - {notification.body}" if notification.body else "",
        )
        return "written to Kai's log"


class NtfyChannel:
    """Publishes to an ntfy topic over HTTP.

    Sends JSON to the server root rather than plain text to `/{topic}`, because
    the plain-text form carries the title in a header and HTTP headers are
    ASCII. A title with an accent in it is not an error worth having.
    """

    name = "ntfy"

    def __init__(
        self,
        server: str,
        topic: str,
        token: str = "",
        timeout: float = TIMEOUT,
        opener: Callable[..., Any] = urllib.request.urlopen,
    ) -> None:
        self._server = server.rstrip("/")
        self._topic = topic
        self._token = token
        self._timeout = timeout
        self._opener = opener

    def send(self, notification: Notification) -> str:
        payload = {
            "topic": self._topic,
            "title": notification.title,
            "message": notification.body or notification.title,
        }
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        request = urllib.request.Request(
            self._server,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with self._opener(request, timeout=self._timeout) as response:
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as error:
            # The body usually says which of the two it is - an unknown topic
            # and a rejected token look identical from the status alone.
            detail = error.read().decode("utf-8", "replace")[:200] if error.fp else ""
            raise NotificationError(
                f"ntfy refused the notification: {error.code} {detail}".strip()
            ) from error
        except (urllib.error.URLError, OSError) as error:
            raise NotificationError(
                f"ntfy at {self._server} is unreachable: {error}"
            ) from error
        return f"published to {self._server} as {status}"


class WebhookChannel:
    """POSTs the notification as JSON to a URL the owner chose (2026-09-29).

    For automation tools - n8n, Home Assistant, a desktop listener - which take
    a webhook and decide for themselves what to do with it. The body is
    `{"source": "kai", "title", "body", "sent_at"}`; nothing else about Kai
    leaves the machine.

    With a secret, the body is signed: `X-Kai-Signature: sha256=<hex>`, an
    HMAC-SHA256 of the exact bytes sent, so the receiver can tell Kai from
    anybody else who learns the URL. Without one, the URL is the only secret.
    """

    name = "webhook"

    def __init__(
        self,
        url: str,
        secret: str = "",
        timeout: float = TIMEOUT,
        opener: Callable[..., Any] = urllib.request.urlopen,
    ) -> None:
        self._url = url
        self._secret = secret
        self._timeout = timeout
        self._opener = opener

    def send(self, notification: Notification) -> str:
        body = json.dumps(
            {
                "source": "kai",
                "title": notification.title,
                "body": notification.body,
                "sent_at": datetime.now(UTC).isoformat(),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "kai-outbound"}
        if self._secret:
            digest = hmac.new(self._secret.encode(), body, hashlib.sha256).hexdigest()
            headers["X-Kai-Signature"] = f"sha256={digest}"
        request = urllib.request.Request(
            self._url, data=body, headers=headers, method="POST"
        )
        try:
            with self._opener(request, timeout=self._timeout) as response:
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:200] if error.fp else ""
            raise NotificationError(
                f"the webhook refused the notification: {error.code} {detail}".strip()
            ) from error
        except (urllib.error.URLError, OSError) as error:
            raise NotificationError(f"the webhook is unreachable: {error}") from error
        return f"posted to the webhook as {status}"


KNOWN = ("log", "ntfy", "webhook")


def build_channels(config: OutboundConfig) -> tuple[Channel, ...]:
    """Turn configuration into the channels it names.

    A channel that is named and not usable **raises** rather than being skipped.
    The whole module exists because a failure went unreported for a day; a
    notification channel that silently does nothing would be the same bug
    wearing this module's name.
    """
    channels: list[Channel] = []
    for name in sorted(config.channels):
        if name == "log":
            channels.append(LogChannel())
        elif name == "ntfy":
            if not config.ntfy_topic:
                raise ConfigError(
                    "KAI_OUTBOUND_CHANNELS names 'ntfy' and KAI_NTFY_TOPIC is "
                    "empty; there is nowhere to publish to"
                )
            channels.append(
                NtfyChannel(config.ntfy_server, config.ntfy_topic, config.ntfy_token)
            )
        elif name == "webhook":
            url = config.webhook_url
            if not url.startswith(("https://", "http://")):
                raise ConfigError(
                    "KAI_OUTBOUND_CHANNELS names 'webhook' and "
                    "KAI_OUTBOUND_WEBHOOK_URL is not an http(s) URL"
                )
            channels.append(WebhookChannel(url, config.webhook_secret))
        else:
            raise ConfigError(
                f"unknown outbound channel {name!r}; known: {', '.join(KNOWN)}"
            )
    return tuple(channels)
