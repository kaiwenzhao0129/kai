"""Outbound - the module by which Kai reaches a person.

The tests are organised around the two things that make it different from every
other module: it acts on the world, and it must not act on words a model wrote.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from kai.config import OutboundConfig
from kai.errors import ConfigError, NotificationError
from kai.outbound import Outbound, State
from kai.outbound.channels import (
    Channel,
    LogChannel,
    NtfyChannel,
    build_channels,
)
from kai.outbound.models import MAX_TITLE, Notification, fingerprint


class Recording:
    """A channel that accepts everything and remembers it."""

    name = "recording"

    def __init__(self) -> None:
        self.sent: list[Notification] = []

    def send(self, notification: Notification) -> str:
        self.sent.append(notification)
        return "recorded"


class Broken:
    """A channel that is down, which is the case the module exists for."""

    name = "broken"

    def send(self, notification: Notification) -> str:
        raise NotificationError("the host is unreachable")


@pytest.fixture
def channel() -> Recording:
    return Recording()


@pytest.fixture
def outbound(channel: Recording) -> Outbound:
    made = Outbound.in_memory(channels=(channel,))
    yield made
    made.close()


# -- sending -----------------------------------------------------------------


def test_a_notification_reaches_the_channel(outbound, channel) -> None:
    outbound.notify(title="the model server is down", body="since 04:12")
    assert [n.title for n in channel.sent] == ["the model server is down"]


def test_a_send_is_recorded_as_sent(outbound) -> None:
    (delivery,) = outbound.notify(title="hello")
    assert delivery.state is State.SENT
    assert delivery.channel == "recording"
    assert delivery.settled_at is not None


def test_every_channel_is_tried(channel) -> None:
    made = Outbound.in_memory(channels=(Broken(), channel))
    deliveries = made.notify(title="two channels")
    assert {d.channel: d.state for d in deliveries} == {
        "broken": State.FAILED,
        "recording": State.SENT,
    }
    assert len(channel.sent) == 1
    made.close()


def test_a_broken_channel_does_not_raise() -> None:
    """The whole point. A channel that is down must not take out the task that
    asked - the notification is lost, and the record of trying is not."""
    made = Outbound.in_memory(channels=(Broken(),))
    (delivery,) = made.notify(title="nobody will hear this")
    assert delivery.state is State.FAILED
    assert "unreachable" in delivery.detail
    made.close()


def test_a_failure_is_recorded_with_the_wording_intact() -> None:
    """`GET /outbound` has to be able to say what Kai was trying to tell you,
    not only that it failed to."""
    made = Outbound.in_memory(channels=(Broken(),))
    made.notify(title="disk is full", body="/ is at 99%")
    (delivery,) = made.history()
    assert delivery.title == "disk is full"
    assert delivery.body == "/ is at 99%"
    made.close()


def test_an_empty_title_is_refused(outbound) -> None:
    with pytest.raises(ValueError):
        outbound.notify(title="   ")


def test_a_long_title_is_truncated(outbound, channel) -> None:
    outbound.notify(title="x" * 500)
    assert len(channel.sent[0].title) == MAX_TITLE


# -- recorded before attempted -----------------------------------------------


def test_the_row_exists_before_the_send() -> None:
    """A crash between recording and sending must leave evidence. The channel
    looks at the store mid-send to prove the row is already there."""
    seen: list[str] = []

    class Peeking:
        name = "peeking"

        def send(self, notification: Notification) -> str:
            seen.extend(d.state.value for d in made.history())
            return "peeked"

    made = Outbound.in_memory(channels=(Peeking(),))
    made.notify(title="look at the store while sending")
    assert seen == ["pending"]
    made.close()


# -- deduplication -----------------------------------------------------------


def test_the_same_notification_twice_is_suppressed(outbound, channel) -> None:
    outbound.notify(title="brain-answers is failing")
    outbound.notify(title="brain-answers is failing")
    assert len(channel.sent) == 1
    assert [d.state for d in outbound.history()] == [State.SUPPRESSED, State.SENT]


def test_a_suppression_is_recorded_not_dropped(outbound) -> None:
    outbound.notify(title="same")
    outbound.notify(title="same")
    (suppressed, _) = outbound.history()
    assert suppressed.state is State.SUPPRESSED
    assert "deduplication window" in suppressed.detail


def test_a_different_body_gets_through(outbound, channel) -> None:
    """The property the default key exists for: a second check starting to fail
    changes the wording, so it is a new notification rather than more of the
    old one."""
    outbound.notify(title="Kai self-check: 1 failing", body="brain-answers")
    outbound.notify(
        title="Kai self-check: 2 failing", body="brain-answers\nmemory-recalls"
    )
    assert len(channel.sent) == 2


def test_suppressions_do_not_extend_the_window() -> None:
    """A repeating alert must not silence itself for ever. The window is
    measured from the last thing that actually reached somebody."""
    made = Outbound.in_memory(
        config=OutboundConfig(dedup_minutes=0.001), channels=(Recording(),)
    )
    made.notify(title="repeating")
    made.notify(title="repeating")
    import time

    time.sleep(0.1)
    (delivery, *_) = made.notify(title="repeating")
    assert delivery.state is State.SENT
    made.close()


def test_deduplication_can_be_switched_off(channel) -> None:
    made = Outbound.in_memory(
        config=OutboundConfig(dedup_minutes=0), channels=(channel,)
    )
    made.notify(title="again")
    made.notify(title="again")
    assert len(channel.sent) == 2
    made.close()


def test_an_explicit_key_collapses_different_wording(channel) -> None:
    made = Outbound.in_memory(channels=(channel,))
    made.notify(title="first wording", key="the-same-thing")
    made.notify(title="second wording", key="the-same-thing")
    assert len(channel.sent) == 1
    made.close()


# -- rate limiting -----------------------------------------------------------


def test_the_hourly_limit_stops_sending(channel) -> None:
    made = Outbound.in_memory(
        config=OutboundConfig(per_hour=2, dedup_minutes=0), channels=(channel,)
    )
    for n in range(4):
        made.notify(title=f"notification {n}")
    assert len(channel.sent) == 2
    refused = [d for d in made.history() if d.state is State.REFUSED]
    assert len(refused) == 2
    assert "already sent this hour" in refused[0].detail
    made.close()


def test_failures_do_not_spend_the_budget() -> None:
    """A channel that never delivered anything has not made noise, and the
    limit is about noise."""
    made = Outbound.in_memory(
        config=OutboundConfig(per_hour=1, dedup_minutes=0), channels=(Broken(),)
    )
    for n in range(3):
        made.notify(title=f"attempt {n}")
    assert all(d.state is State.FAILED for d in made.history())
    made.close()


# -- refusals ----------------------------------------------------------------


class Stopped:
    stopped = True

    def stop_state(self):
        class Stop:
            reason = "the user pressed stop"

        return Stop()


def test_the_stop_switch_silences_kai(channel) -> None:
    """A halted Kai that keeps messaging is not halted."""
    made = Outbound.in_memory(channels=(channel,), governor=Stopped())
    (delivery,) = made.notify(title="this must not go out")
    assert delivery.state is State.REFUSED
    assert "stopped" in delivery.detail
    assert channel.sent == []
    made.close()


def test_nothing_configured_is_recorded_rather_than_ignored() -> None:
    """The default. Kai says nothing unprompted - and writes down that it
    would have, which is how somebody finds out the channel was never set up.
    """
    made = Outbound.in_memory()
    assert made.available is False
    (delivery,) = made.notify(title="nowhere to send this")
    assert delivery.state is State.REFUSED
    assert delivery.channel == ""
    assert "KAI_OUTBOUND_CHANNELS" in delivery.detail
    made.close()


def test_a_refusal_never_counts_as_delivered() -> None:
    made = Outbound.in_memory()
    (delivery,) = made.notify(title="unheard")
    assert delivery.delivered is False
    made.close()


# -- channels ----------------------------------------------------------------


def test_the_log_channel_needs_nothing(caplog) -> None:
    with caplog.at_level("WARNING"):
        detail = LogChannel().send(Notification("a title", "a body", "k"))
    assert "a title" in caplog.text
    assert detail == "written to Kai's log"


def test_ntfy_publishes_json() -> None:
    captured: dict[str, object] = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def opener(request, timeout=0):
        captured["url"] = request.full_url
        captured["body"] = request.data.decode("utf-8")
        captured["auth"] = request.headers.get("Authorization")
        return Response()

    channel = NtfyChannel("https://ntfy.example/", "kai-alerts", "tok", opener=opener)
    detail = channel.send(Notification("title", "body", "k"))

    assert captured["url"] == "https://ntfy.example"
    assert '"topic": "kai-alerts"' in str(captured["body"])
    assert captured["auth"] == "Bearer tok"
    assert "200" in detail


def test_ntfy_sends_a_title_with_an_accent() -> None:
    """The reason it is JSON rather than the header form: HTTP headers are
    ASCII, and a title with an accent in it is not an error worth having."""
    seen: dict[str, str] = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def opener(request, timeout=0):
        seen["body"] = request.data.decode("utf-8")
        return Response()

    NtfyChannel("https://ntfy.example", "t", opener=opener).send(
        Notification("café is down", "", "k")
    )
    assert "caf\\u00e9" in seen["body"] or "café" in seen["body"]


def test_ntfy_turns_a_dead_host_into_a_notification_error() -> None:
    import urllib.error

    def opener(request, timeout=0):
        raise urllib.error.URLError("no route to host")

    channel = NtfyChannel("https://ntfy.example", "t", opener=opener)
    with pytest.raises(NotificationError, match="unreachable"):
        channel.send(Notification("t", "b", "k"))


# -- building channels from configuration ------------------------------------


def test_no_channels_by_default() -> None:
    assert build_channels(OutboundConfig()) == ()


def test_the_log_channel_is_built_by_name() -> None:
    (built,) = build_channels(OutboundConfig(channels=frozenset({"log"})))
    assert built.name == "log"


def test_ntfy_without_a_topic_raises_rather_than_being_skipped() -> None:
    """A notification channel that silently does nothing is the bug this whole
    module exists to remove."""
    with pytest.raises(ConfigError, match="KAI_NTFY_TOPIC"):
        build_channels(OutboundConfig(channels=frozenset({"ntfy"})))


def test_an_unknown_channel_raises() -> None:
    with pytest.raises(ConfigError, match="unknown outbound channel"):
        build_channels(OutboundConfig(channels=frozenset({"carrier-pigeon"})))


def test_a_channel_satisfies_the_protocol() -> None:
    channels: tuple[Channel, ...] = (LogChannel(), NtfyChannel("http://x", "t"))
    assert [c.name for c in channels] == ["log", "ntfy"]


# -- keys --------------------------------------------------------------------


def test_the_same_wording_fingerprints_the_same() -> None:
    assert fingerprint("a", "b") == fingerprint("a", "b")
    assert fingerprint("a", "b") != fingerprint("a", "c")


def test_a_given_key_wins() -> None:
    assert fingerprint("a", "b", "mine") == "mine"


# -- history -----------------------------------------------------------------


def test_history_is_newest_first(outbound) -> None:
    outbound.notify(title="first")
    outbound.notify(title="second")
    assert [d.title for d in outbound.history()] == ["second", "first"]


def test_history_filters_by_state(outbound) -> None:
    outbound.notify(title="sent one")
    outbound.notify(title="sent one")
    assert [d.state for d in outbound.history(state=State.SENT)] == [State.SENT]


def test_sent_since_ignores_older_rows(outbound) -> None:
    outbound.notify(title="recent")
    assert outbound._store.sent_since(datetime.now(UTC) - timedelta(hours=1)) == 1
    assert outbound._store.sent_since(datetime.now(UTC) + timedelta(hours=1)) == 0


# -- recovery ----------------------------------------------------------------
#
# Kai alerted hourly that a check was failing and said nothing when it
# recovered, so "fixed" and "the notifications broke" looked identical.


def test_nothing_outstanding_sends_nothing(outbound, channel) -> None:
    """A system that greets you every half hour to say it is still fine is one
    you stop reading, which costs the alert this module exists to deliver."""
    assert outbound.resolve(prefix="self-check:", title="recovered") == []
    assert channel.sent == []


def test_a_recovery_is_sent_after_an_alert(outbound, channel) -> None:
    outbound.notify(title="1 failing", key="self-check:brain-answers")
    (delivery,) = outbound.resolve(prefix="self-check:", title="recovered")
    assert delivery.state is State.SENT
    assert [n.title for n in channel.sent] == ["1 failing", "recovered"]


def test_a_recovery_is_sent_once(outbound, channel) -> None:
    outbound.notify(title="1 failing", key="self-check:brain-answers")
    outbound.resolve(prefix="self-check:", title="recovered")
    assert outbound.resolve(prefix="self-check:", title="recovered") == []
    assert len(channel.sent) == 2


def test_a_fault_that_returns_is_reported_again(outbound, channel) -> None:
    """A flapping failure must not hide behind the report that it stopped.

    Deduplication suppresses the repetition of something *still true*. Once a
    fault has been declared over, the same fault happening again is news - so
    the second alert gets through even inside the hour-long window, and can be
    resolved in its turn.
    """
    for _ in range(2):
        outbound.notify(title="1 failing", key="self-check:brain-answers")
        outbound.resolve(prefix="self-check:", title="recovered")
    assert [n.title for n in channel.sent] == [
        "1 failing",
        "recovered",
        "1 failing",
        "recovered",
    ]


def test_an_unresolved_alert_is_still_suppressed(outbound, channel) -> None:
    """The ordinary case, unchanged: repeating something still true is noise."""
    outbound.notify(title="1 failing", key="self-check:brain-answers")
    outbound.notify(title="1 failing", key="self-check:brain-answers")
    assert [n.title for n in channel.sent] == ["1 failing"]


def test_a_recovery_resolves_whichever_alert_went_out(outbound, channel) -> None:
    """The alert key carries *which* checks failed, so it changes while the
    fault is open. One failure becoming two rewrites it."""
    outbound.notify(title="1 failing", key="self-check:brain-answers")
    outbound.notify(title="2 failing", key="self-check:brain-answers,memory-recall")
    (delivery,) = outbound.resolve(prefix="self-check:", title="recovered")
    assert delivery.key == "self-check:brain-answers,memory-recall:resolved"


def test_a_resolution_is_never_itself_outstanding(outbound) -> None:
    outbound.notify(title="1 failing", key="self-check:brain-answers")
    outbound.resolve(prefix="self-check:", title="recovered")
    # The resolution shares the family prefix by construction; if it counted as
    # outstanding, resolving would resolve the resolution, for ever.
    assert outbound.resolve(prefix="self-check:", title="recovered") == []


def test_an_unrelated_family_is_not_resolved(outbound, channel) -> None:
    outbound.notify(title="backups failed", key="backups:nightly")
    assert outbound.resolve(prefix="self-check:", title="recovered") == []
    assert len(channel.sent) == 1


def test_a_stopped_kai_does_not_send_a_recovery(channel) -> None:
    made = Outbound.in_memory(channels=(channel,))
    made.notify(title="1 failing", key="self-check:brain-answers")
    made._governor = Stopped()
    (delivery,) = made.resolve(prefix="self-check:", title="recovered")
    assert delivery.state is State.REFUSED
    assert len(channel.sent) == 1
    made.close()
