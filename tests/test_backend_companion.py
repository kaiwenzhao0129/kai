"""The companion renderer.

A page cannot be unit-tested for whether it looks like anything. What can be
tested is the seam: that it reads the bus rather than inventing state, and that
it knows every word the bus can say to it.

The second one is the test worth having. A renderer that silently draws
`neutral` for an emotion nobody taught it is exactly the class of defect this
project keeps finding - built, wired, and quietly not doing the thing.
"""

from __future__ import annotations

from kai.backend.companion_page import PAGE, render
from kai.backend.device import ACTIVITIES, EMOTIONS


def test_the_page_is_served(client):
    response = client.get("/companion")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_it_draws_every_emotion_the_device_can_hold():
    """The FACES table must cover `device.EMOTIONS`.

    If somebody adds `confused` - which `specs/phase-5.md` step 6 asks for and
    the vocabulary does not have - this fails and names the file to change,
    rather than the face quietly falling back to neutral for a mood Kai is
    genuinely in.
    """
    missing = [emotion for emotion in sorted(EMOTIONS) if f"  {emotion}:" not in PAGE]
    assert not missing, f"companion_page.py draws no face for: {missing}"


def test_it_has_something_to_show_for_every_activity():
    """Same argument, for what Kai is doing rather than feeling."""
    missing = [
        activity
        for activity in sorted(ACTIVITIES)
        if f'data-activity="{activity}"' not in PAGE
    ]
    assert not missing, f"companion_page.py shows nothing for: {missing}"


def test_it_reads_the_bus_and_does_not_poll():
    """`device.py` argues that every expression reads one fact from the stream,
    because a consumer that polls drifts and drift reads as a box of parts."""
    assert "/device/stream" in PAGE
    assert "EventSource" in PAGE
    assert '/device"' not in PAGE.replace("/device/stream", "")


def test_it_watches_for_silence_as_well_as_errors():
    """Killing the backend behind a proxy that holds the socket open produces no
    error event at all - measured on 2026-09-17, with the face still smiling.
    So liveness is a deadline, and the heartbeat it listens for is the named
    event `routes/device.py` now sends."""
    assert 'addEventListener("heartbeat"' in PAGE
    assert "SILENCE_MS" in PAGE


def test_render_returns_the_page():
    assert render() is PAGE
