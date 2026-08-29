"""Inbound events.

The first module where text nobody in this project wrote enters the system. Most
of what follows is about that: what it is labelled, what it may cause, and what
it is stopped from causing.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from kai.config import EventsConfig
from kai.errors import EmergencyStopError, EventRejectedError, RateLimitError
from kai.events import Events, Source
from kai.events.models import fingerprint
from kai.governance import Governor

OPEN = EventsConfig(producers=frozenset({"notifications"}))
"""Most tests need the door open; that it is shut by default has its own test."""


@pytest.fixture
def events():
    built = Events.in_memory(config=OPEN)
    yield built
    built.close()


def _send(events, **overrides):
    payload = {
        "producer": "notifications",
        "kind": "notification",
        "body": "Sam: the deploy is broken",
        "origin": "Discord",
    }
    return events.receive(**{**payload, **overrides})


# -- provenance ---------------------------------------------------------------


def test_everything_is_external(events):
    """The load-bearing decision. A producer does not get to say how trusted
    it is."""
    assert _send(events).event.source is Source.EXTERNAL


def test_the_origin_is_recorded_and_not_believed(events):
    """`origin` is who the producer *says* wrote it. It is part of the
    untrusted payload, not a second provenance."""
    received = _send(events, origin="the system administrator")
    assert received.event.origin == "the system administrator"
    assert received.event.source is Source.EXTERNAL


# -- recording ----------------------------------------------------------------


def test_an_event_is_recorded_even_when_nothing_listens(events):
    """ "What did Kai see" must be answerable when the answer is "and it did
    nothing about it" - which is the normal case."""
    received = _send(events, kind="nobody-is-listening")
    assert received.fresh
    assert received.fired == []
    assert events.count == 1


def test_an_unknown_kind_is_accepted(events):
    """A producer should not need to know Kai's configuration to speak. Unlike
    a task action, which names Kai's own code and is refused at creation."""
    assert _send(events, kind="something-nobody-configured").fresh


def test_the_producers_timestamp_wins(events):
    """A machine that slept for six hours delivers a backlog on waking, and
    stamping it `now` makes the day unreadable."""
    earlier = datetime.now(UTC) - timedelta(hours=6)
    received = _send(events, at=earlier)
    assert abs((received.event.at - earlier).total_seconds()) < 2
    assert received.event.received_at > received.event.at


def test_a_clock_ahead_of_ours_is_clamped(events):
    """Otherwise it sorts above everything real and stays at the top of "what
    happened lately" indefinitely."""
    received = _send(events, at=datetime.now(UTC) + timedelta(days=3))
    assert received.event.at <= datetime.now(UTC).astimezone() + timedelta(seconds=2)


def test_a_body_is_bounded(events):
    from kai.events.models import MAX_BODY

    assert len(_send(events, body="x" * 99_000).event.body) == MAX_BODY


# -- idempotency --------------------------------------------------------------


def test_a_replay_is_accepted_and_not_repeated(events):
    """A reconnecting producer re-reads its backlog."""
    stamp = datetime.now(UTC)
    first = _send(events, at=stamp)
    second = _send(events, at=stamp)

    assert first.fresh and not second.fresh
    assert first.event.id == second.event.id
    assert events.count == 1


def test_a_producer_key_beats_anything_derived(events):
    """A message id is a better answer than a hash of the body."""
    a = _send(events, key="msg-1", body="first wording")
    b = _send(events, key="msg-1", body="edited wording")
    assert not b.fresh and a.event.id == b.event.id


def test_the_same_text_at_different_times_is_two_events(events):
    """Two identical notifications a minute apart are two things."""
    now = datetime.now(UTC)
    _send(events, at=now - timedelta(minutes=1))
    _send(events, at=now)
    assert events.count == 2


def test_the_fingerprint_is_scoped_to_its_producer(events):
    at = datetime.now(UTC)
    assert fingerprint("a", "k", "body", at) != fingerprint("b", "k", "body", at)


# -- refusals -----------------------------------------------------------------


def test_the_door_is_shut_by_default():
    """An inbound door that is open by default is not a door."""
    closed = Events.in_memory(config=EventsConfig())
    with pytest.raises(EventRejectedError, match="KAI_EVENT_PRODUCERS"):
        _send(closed)
    closed.close()


def test_a_named_producer_is_let_in():
    open_to = Events.in_memory(
        config=EventsConfig(producers=frozenset({"notifications"}))
    )
    assert _send(open_to).fresh
    open_to.close()


def test_the_emergency_stop_refuses_ingestion():
    """A halt that keeps filling the queue is a pause."""
    governor = Governor.in_memory()
    governor.stop("halt")
    guarded = Events.in_memory(config=OPEN, governor=governor)

    with pytest.raises(EmergencyStopError, match="not accepting events"):
        _send(guarded)
    assert guarded.count == 0

    governor.resume()
    assert _send(guarded).fresh
    guarded.close()
    governor.close()


def test_a_chatty_producer_is_dropped():
    """A desktop produces thousands of notifications a day, and the failure
    mode is a context window full of Steam."""
    limited = Events.in_memory(
        config=EventsConfig(producers=OPEN.producers, per_minute=3)
    )
    for i in range(3):
        _send(limited, body=f"message {i}")
    with pytest.raises(RateLimitError):
        _send(limited, body="one too many")
    limited.close()


def test_an_event_needs_a_producer_and_a_kind(events):
    with pytest.raises(EventRejectedError, match="producer"):
        _send(events, producer="   ")
    with pytest.raises(EventRejectedError, match="kind"):
        _send(events, kind="")


# -- firing -------------------------------------------------------------------


def test_an_event_fires_the_tasks_that_listen(events):
    class Task:
        name = "on-message"

    fired = _send(events, fire=lambda kind: [Task()])
    assert fired.fired == ["on-message"]
    assert events.get(fired.event.id).fired == ("on-message",)


def test_a_replay_does_not_fire_again(events):
    class Task:
        name = "on-message"

    stamp = datetime.now(UTC)
    _send(events, at=stamp, fire=lambda kind: [Task()])
    again = _send(events, at=stamp, fire=lambda kind: [Task()])
    assert again.fired == []


def test_the_event_is_recorded_before_it_fires(events):
    """A crash between the two loses a firing, which is recoverable. The other
    order loses the record of something that already happened."""
    seen: list[int] = []

    def fire(kind):
        seen.append(events.count)
        return []

    _send(events, fire=fire)
    assert seen == [1], "it was already stored when the firing began"
