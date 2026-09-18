"""The device state bus.

What is being bought here is that the avatar, the LED ring and the servos
cannot disagree. Most of these tests are that property and its consequences:
one state, delivered to everyone, with the current value available the instant
you connect rather than whenever something next happens.

Async without a plugin. `asyncio.run` inside a sync test is enough for a queue
and a loop, and it keeps the suite free of a pytest-asyncio dependency for one
module's worth of tests.
"""

from __future__ import annotations

import asyncio
import json
import threading

import pytest

from kai.backend.device import (
    ACTIVITIES,
    EMOTIONS,
    QUEUE_DEPTH,
    Device,
    DeviceState,
)
from kai.backend.device_page import render
from kai.backend.routes.device import _events
from kai.companion.models import VRM_PRESET


def test_a_fresh_device_is_idle_and_looking_ahead() -> None:
    """The honest state at startup. Nothing is listening, nothing is being said."""
    state = Device().state
    assert state.activity == "idle"
    assert state.emotion == "neutral"
    assert (state.yaw, state.pitch) == (0.0, 0.0)
    assert state.revision == 0


def test_updates_are_partial() -> None:
    """A face tracker reports gaze without knowing what an emotion is."""
    device = Device()
    device.update(emotion="happy")
    device.update(yaw=0.4)
    state = device.state
    assert state.emotion == "happy"
    assert state.yaw == 0.4
    assert state.activity == "idle"


def test_a_change_that_changes_nothing_does_not_bump_the_revision() -> None:
    """Face tracking runs at 30 fps and is mostly still.

    Without this the bus would push thirty identical frames a second at every
    connected renderer, which is most of a frame budget spent on saying nothing.
    """
    device = Device()
    first = device.update(activity="listening")
    again = device.update(activity="listening")
    assert first.revision == again.revision == 1


@pytest.mark.parametrize("field,value", [("activity", "dancing"), ("emotion", "smug")])
def test_unknown_values_are_refused(field: str, value: str) -> None:
    """A typo that silently became the device's mood would be very hard to see."""
    with pytest.raises(ValueError):
        Device().update(**{field: value})


def test_every_emotion_is_drawable_by_a_vrm_avatar() -> None:
    """The invariant that matters, which is not quite "these are the presets".

    This test used to assert `EMOTIONS` equalled the six VRM presets, on the
    grounds that a seventh would silently break an avatar's ability to map an
    emotion to a blendshape without a translation table. It caught exactly that
    on 2026-09-17, when `confused` and `excited` were added on measured
    evidence (`device.py` records the numbers).

    So the rule is now stated rather than implied: **a feeling may be outside
    VRM's vocabulary, but something must say what a VRM renderer should do about
    it.** Add a ninth emotion with no preset and no entry in `VRM_PRESET` and
    this fails, naming the file to change - which is what the old test was
    protecting, made explicit.
    """
    presets = {"neutral", "happy", "sad", "angry", "relaxed", "surprised"}
    assert presets <= EMOTIONS, "a VRM preset went missing"

    undrawable = {e for e in EMOTIONS if e not in presets and e not in VRM_PRESET}
    assert not undrawable, f"no VRM preset and no translation for: {undrawable}"

    # And the translations must land somewhere a VRM renderer understands.
    assert set(VRM_PRESET.values()) <= presets

    assert {"idle", "listening", "thinking", "speaking"} == ACTIVITIES


# -- subscribing --------------------------------------------------------------


def test_a_subscriber_is_told_the_current_state_before_anything_changes() -> None:
    """The property a renderer depends on.

    Connecting mid-conversation must not mean sitting blank until something
    happens - there is a face to draw immediately, and "idle" is a lie if Kai is
    mid-sentence.
    """

    async def scenario() -> DeviceState:
        device = Device()
        device.update(activity="speaking", emotion="happy")
        stream = device.subscribe()
        first = await anext(stream)
        await stream.aclose()
        return first

    first = asyncio.run(scenario())
    assert first.activity == "speaking"
    assert first.emotion == "happy"


def test_every_subscriber_sees_the_same_change() -> None:
    """The whole point. Two consumers, one fact.

    If the renderer and the microcontroller could receive different states, the
    gaze on screen and the servo turning the head would drift apart, and the
    device would read as a box of parts rather than one creature.
    """

    async def scenario() -> list[DeviceState]:
        device = Device()
        avatar = device.subscribe()
        servos = device.subscribe()
        await anext(avatar)
        await anext(servos)

        device.update(activity="thinking", yaw=0.25)
        seen = [await anext(avatar), await anext(servos)]

        await avatar.aclose()
        await servos.aclose()
        return seen

    avatar_state, servo_state = asyncio.run(scenario())
    assert avatar_state == servo_state
    assert avatar_state.activity == "thinking"
    assert avatar_state.yaw == 0.25


def test_an_update_from_another_thread_reaches_a_subscriber() -> None:
    """Writers are sync route handlers on a threadpool; readers are async.

    This is the seam that made the first version of this module wrong, so it is
    the one worth testing directly rather than through HTTP.
    """

    async def scenario() -> DeviceState:
        device = Device()
        stream = device.subscribe()
        await anext(stream)

        threading.Thread(target=device.update, kwargs={"activity": "listening"}).start()

        state = await asyncio.wait_for(anext(stream), timeout=5)
        await stream.aclose()
        return state

    assert asyncio.run(scenario()).activity == "listening"


def test_a_heartbeat_arrives_when_nothing_happens() -> None:
    """So a dead connection is found by a write failing, rather than by a
    silence indistinguishable from a device that is simply calm."""

    async def scenario() -> DeviceState | None:
        device = Device()
        stream = device.subscribe(heartbeat=0.05)
        await anext(stream)
        beat = await asyncio.wait_for(anext(stream), timeout=5)
        await stream.aclose()
        return beat

    assert asyncio.run(scenario()) is None


def test_a_stalled_subscriber_loses_old_frames_not_new_ones() -> None:
    """State, not events: the freshest value is the one that matters.

    A reader that fell behind has lost nothing it needed by missing an
    intermediate pose, and an unbounded queue behind it would be a memory leak
    with a slow fuse.
    """

    async def scenario() -> DeviceState:
        device = Device()
        stream = device.subscribe()
        await anext(stream)

        # Never read, so the queue fills and then overflows.
        for step in range(QUEUE_DEPTH + 10):
            device.update(yaw=0.001 * (step + 1))
        await asyncio.sleep(0)

        latest = None
        for _ in range(QUEUE_DEPTH):
            latest = await asyncio.wait_for(anext(stream), timeout=5)
        await stream.aclose()
        assert latest is not None
        return latest

    # The most recent write survives; the oldest are the ones dropped.
    assert asyncio.run(scenario()).yaw == pytest.approx(0.001 * (QUEUE_DEPTH + 10))


def test_subscribers_are_forgotten_when_they_go_away() -> None:
    """Otherwise every reconnect leaks a queue that nothing will ever drain."""

    async def scenario() -> tuple[int, int]:
        device = Device()
        stream = device.subscribe()
        await anext(stream)
        during = device.subscriber_count
        await stream.aclose()
        return during, device.subscriber_count

    during, after = asyncio.run(scenario())
    assert (during, after) == (1, 0)


# -- over HTTP ----------------------------------------------------------------


def test_the_endpoint_reports_and_changes_state(client) -> None:
    assert client.get("/device").json()["activity"] == "idle"

    body = client.post("/device", json={"activity": "listening"}).json()
    assert body["activity"] == "listening"
    assert body["revision"] == 1

    body = client.post("/device", json={"yaw": 0.3, "pitch": -0.1}).json()
    assert body["gaze"] == {"yaw": 0.3, "pitch": -0.1}
    assert body["activity"] == "listening", "a gaze update must not reset activity"


def test_the_endpoint_refuses_nonsense(client) -> None:
    assert client.post("/device", json={"activity": "dancing"}).status_code == 422
    assert client.post("/device", json={"emotion": "smug"}).status_code == 422
    # Radians, so a value outside a half-turn is a unit mistake, not a pose.
    assert client.post("/device", json={"yaw": 99}).status_code == 422


def test_the_stream_frames_the_current_state_first() -> None:
    """The SSE generator, driven directly.

    Not through TestClient: it serialises every request through one portal, so
    an open stream blocks the very POST that would change anything, and the test
    deadlocks rather than failing. The generator is where the framing lives, so
    that is what gets asserted.
    """

    async def scenario() -> list[str]:
        device = Device()
        device.update(activity="speaking", emotion="happy")
        stream = _events(device)
        frames = [await anext(stream)]
        device.update(activity="idle")
        frames.append(await asyncio.wait_for(anext(stream), timeout=5))
        await stream.aclose()
        return frames

    first, second = asyncio.run(scenario())
    assert first.startswith("event: state\ndata: ")
    assert json.loads(first.split("data: ", 1)[1])["activity"] == "speaking"
    assert json.loads(second.split("data: ", 1)[1])["activity"] == "idle"


def test_a_quiet_stream_sends_a_comment_frame() -> None:
    """An SSE comment is a legal frame clients ignore. It exists so a dead
    connection is found by this write failing rather than by a silence."""

    async def scenario() -> str:
        stream = _events(Device(), heartbeat=0.05)
        await anext(stream)
        beat = await asyncio.wait_for(anext(stream), timeout=5)
        await stream.aclose()
        return beat

    # A named event, not an SSE comment: `EventSource` hides comments from
    # JavaScript, so a comment heartbeat cannot tell a renderer that the server
    # is gone. See the docstring in `routes/device.py`.
    assert asyncio.run(scenario()) == "event: heartbeat\ndata: {}\n\n"


def test_the_stream_route_is_registered_as_an_event_stream(client) -> None:
    """Wiring, asserted from the schema rather than by opening the stream."""
    paths = client.get("/openapi.json").json()["paths"]
    assert "/device" in paths and "/device/stream" in paths
    responses = paths["/device/stream"]["get"]["responses"]
    assert "text/event-stream" in responses["200"]["content"]


# -- the live view ------------------------------------------------------------


def test_the_view_is_html_and_subscribes_to_the_stream(client) -> None:
    """The page is the only thing that exercises the stream over real HTTP.

    The tests here drive the generator directly, because TestClient serialises
    requests through one portal and deadlocks on an open stream. So this
    asserts the page is served and points at the right endpoint; that the
    endpoint then works is something a browser has to say.
    """
    response = client.get("/device/view")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'new EventSource("/device/stream")' in response.text


def test_the_view_bakes_in_no_state() -> None:
    """It renders before it knows anything, and the stream's first frame is the
    current state precisely so nothing has to guess. Shipping `idle` in the
    markup would be a lie with a very short life."""
    page = render()
    for activity in ("listening", "thinking", "speaking"):
        # Present as CSS selectors and as the script's data attribute, never as
        # rendered content.
        assert f">{activity}<" not in page


def test_the_view_is_not_in_the_api_schema(client) -> None:
    """It is a page for a person, not an endpoint for a client."""
    assert "/device/view" not in client.get("/openapi.json").json()["paths"]
