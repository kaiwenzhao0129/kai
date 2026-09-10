"""The bridge that lets Kai see what the desktop already said.

`producers/notifications.py` reads the session bus and posts to `/events`. It
runs as its own process inside the graphical session, so the tests that matter
here are about the two things a separate process gets wrong: where it thinks
Kai is, and what it is willing to forward.
"""

from __future__ import annotations

from dataclasses import replace

from kai.config import load_config
from kai.producers.notifications import PRODUCER, Bridge, Notification


def test_it_forwards_nothing_by_default() -> None:
    """This process can see a password manager's notifications and a bank's.

    An allowlist that defaults to permissive would be the single worst default
    in the system.
    """
    bridge = Bridge("http://example.invalid", token=None, allow=[])

    assert bridge.permitted("Signal") is False
    assert bridge.permitted("anything at all") is False


def test_only_named_applications_are_forwarded() -> None:
    bridge = Bridge("http://example.invalid", token=None, allow=["Signal"])

    assert bridge.permitted("Signal") is True
    assert bridge.permitted("Bitwarden") is False


def test_it_follows_the_deployment_rather_than_loopback() -> None:
    """`client_url`, not `url`.

    One answers "which interface does the server bind", the other "where does a
    client connect". They stopped having the same answer when the backend moved
    to the tailnet - which broke the desktop client, and had already broken this
    through a `KAI_BACKEND_URL` pinned in the unit file.
    """
    config = load_config(
        environ={
            "KAI_BACKEND_HOST": "100.68.170.10",
            "KAI_AUTH_TOKEN": "a-token-long-enough-to-be-accepted",
            "KAI_CLIENT_BASE_URL": "http://100.68.170.10:8765",
        }
    )
    assert config.backend.client_url == "http://100.68.170.10:8765"
    assert config.backend.client_url != "http://127.0.0.1:8765"


def test_the_token_travels_with_it() -> None:
    """The backend requires one now, so a bridge without it posts 401 forever."""
    bridge = Bridge("http://example.invalid", token="secret-value", allow=["Signal"])

    assert bridge._token == "secret-value"  # noqa: SLF001


def test_the_producer_name_matches_what_the_backend_allowlists() -> None:
    """The bridge tells you which variable to set when it is refused; if the
    name it posts and the name it names disagree, that advice sends somebody
    round a loop."""
    from kai.config import EventsConfig

    accepted = replace(EventsConfig(), producers=frozenset({PRODUCER}))
    assert PRODUCER in accepted.producers
    assert PRODUCER == "notifications"


def test_a_notification_carries_its_source() -> None:
    """Forwarded text is written by somebody who is not the user, so it has to
    arrive labelled - `docs/events.md` renders it as quoted material for
    exactly this reason."""
    from datetime import UTC, datetime

    notification = Notification(
        app="Signal",
        summary="hi",
        body="there",
        at=datetime(2026, 9, 9, 12, 0, tzinfo=UTC),
    )

    assert notification.app == "Signal"
    # Summary and body joined, which is how a person reads it - and how it
    # reaches the model, as one quoted block rather than two loose fields.
    assert "hi" in notification.text and "there" in notification.text
