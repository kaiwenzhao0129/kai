"""The webhook channel: signed JSON to an automation tool (2026-09-29)."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error

import pytest

from kai.config import OutboundConfig
from kai.errors import ConfigError, NotificationError
from kai.outbound.channels import WebhookChannel, build_channels
from kai.outbound.models import Notification


class _Response:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _capture():
    seen: dict = {}

    def opener(request, timeout=0):
        seen["url"] = request.full_url
        seen["method"] = request.get_method()
        seen["body"] = request.data
        seen["headers"] = {k.lower(): v for k, v in request.header_items()}
        return _Response()

    return seen, opener


def test_it_posts_the_notification_as_json() -> None:
    seen, opener = _capture()
    detail = WebhookChannel("https://n8n.example/hook", opener=opener).send(
        Notification("Backups failed", "Nothing written since Tuesday.", "k")
    )
    body = json.loads(seen["body"])
    assert seen["method"] == "POST"
    assert body["source"] == "kai"
    assert body["title"] == "Backups failed"
    assert body["body"] == "Nothing written since Tuesday."
    assert "sent_at" in body
    assert "x-kai-signature" not in seen["headers"]
    assert "204" in detail


def test_with_a_secret_the_exact_body_is_signed() -> None:
    seen, opener = _capture()
    WebhookChannel("https://n8n.example/hook", "s3cret", opener=opener).send(
        Notification("café", "", "k")
    )
    expected = hmac.new(b"s3cret", seen["body"], hashlib.sha256).hexdigest()
    assert seen["headers"]["x-kai-signature"] == f"sha256={expected}"
    assert json.loads(seen["body"])["title"] == "café"


def test_a_refusal_and_a_dead_host_are_notification_errors() -> None:
    def refuses(request, timeout=0):
        raise urllib.error.HTTPError(request.full_url, 403, "no", {}, None)

    def dead(request, timeout=0):
        raise urllib.error.URLError("no route to host")

    note = Notification("t", "b", "k")
    with pytest.raises(NotificationError, match="403"):
        WebhookChannel("https://x.example", opener=refuses).send(note)
    with pytest.raises(NotificationError, match="unreachable"):
        WebhookChannel("https://x.example", opener=dead).send(note)


def test_it_is_built_by_name_and_refused_without_a_url() -> None:
    (built,) = build_channels(
        OutboundConfig(channels=frozenset({"webhook"}), webhook_url="https://x.example")
    )
    assert built.name == "webhook"
    with pytest.raises(ConfigError, match="KAI_OUTBOUND_WEBHOOK_URL"):
        build_channels(OutboundConfig(channels=frozenset({"webhook"})))
    with pytest.raises(ConfigError, match="KAI_OUTBOUND_WEBHOOK_URL"):
        build_channels(
            OutboundConfig(channels=frozenset({"webhook"}), webhook_url="ftp://x")
        )
