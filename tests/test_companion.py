"""The companion controller: intent in, pose out.

`specs/phase-4.md` §7 asks for this before any 3D, and gives the reason — it is
the decision that lets the LLM, the character model, the renderer and the
animation system each be replaced without rebuilding Kai's brain.

So the tests that matter are about **the line**: what the brain is allowed to
say, what a renderer is allowed to be told, and the fact that exactly one thing
knows both. The controller is pure, which is what makes all of that assertable
without a model, a backend or a renderer.
"""

from __future__ import annotations

import pathlib

import pytest

from kai.companion import Attention, Controller, Intent, Pose
from kai.companion.models import GAZE, THINKING_EXPRESSION


@pytest.fixture
def controller() -> Controller:
    return Controller()


# -- the line -----------------------------------------------------------------


def test_the_controller_imports_nothing_that_could_render(controller) -> None:
    """It may not know what a renderer, a backend or a model is.

    Asserted on the module's own imports rather than trusted, because the way
    this boundary dies is somebody importing the device bus "just to read the
    current state" - at which point the pure function is a method on the
    thing it was meant to be separable from.
    """
    import kai.companion
    import kai.companion.models

    for module in (kai.companion, kai.companion.models):
        imported = {
            name
            for name in dir(module)
            if getattr(getattr(module, name, None), "__module__", "").startswith("kai.")
        }
        assert not any("backend" in n for n in imported)
    for path in (kai.companion.__file__, kai.companion.models.__file__):
        text = pathlib.Path(path).read_text(encoding="utf-8")
        assert "kai.backend" not in text.replace("`kai/backend", "")


def test_an_intent_carries_no_coordinates() -> None:
    """The brain says where to look, never in radians. Radians are a
    renderer's units, and a brain that wrote them would be tied to one body."""
    assert not any(
        isinstance(getattr(Intent(), field), float) for field in ("feeling", "activity")
    )
    assert not hasattr(Intent(), "yaw")
    assert not hasattr(Intent(), "pitch")


def test_a_pose_carries_no_intent() -> None:
    """And the other direction: a renderer is not told *why*."""
    pose = Controller().pose(Intent(attention=Attention.USER))
    assert not hasattr(pose, "attention")
    assert isinstance(pose.yaw, float)


def test_the_controller_holds_nothing(controller) -> None:
    """Stateless, so it cannot become a second place the current state lives.

    There is already one - the device bus - and two would disagree, which is
    the "box of parts" failure `backend/device.py` exists to prevent.
    """
    intent = Intent(feeling="happy", activity="speaking", attention=Attention.USER)
    assert controller.pose(intent) == controller.pose(intent)
    controller.pose(Intent(feeling="sad"))
    assert controller.pose(intent) == controller.pose(intent)


# -- what it decides ----------------------------------------------------------


def test_every_attention_has_a_gaze() -> None:
    """A named place with no angles is an attention a renderer cannot draw."""
    assert set(GAZE) == set(Attention)


def test_ahead_is_not_away() -> None:
    """Looking straight ahead reads as attentive; looking off reads as not
    listening. A companion needs both, so they are two values."""
    assert GAZE[Attention.AHEAD] != GAZE[Attention.AWAY]


def test_thinking_changes_a_neutral_face(controller) -> None:
    """The one composition neither end can make: `lookUp` is a blendshape the
    brain has never heard of, and "is thinking" is a state the renderer is not
    told the meaning of."""
    assert controller.pose(Intent(activity="thinking")).expression == (
        THINKING_EXPRESSION
    )
    assert controller.pose(Intent(activity="idle")).expression == "neutral"


def test_a_felt_emotion_survives_thinking(controller) -> None:
    """A Kai that is thinking *and* pleased should look pleased. The feeling is
    the rarer signal and the one a person actually reads."""
    pose = controller.pose(Intent(feeling="happy", activity="thinking"))
    assert pose.expression == "happy"
    assert pose.emotion == "happy"


def test_emotion_and_expression_are_allowed_to_differ(controller) -> None:
    """The whole reason there are two fields."""
    pose = controller.pose(Intent(feeling="neutral", activity="thinking"))
    assert pose.emotion == "neutral"
    assert pose.expression != pose.emotion


# -- the bus ------------------------------------------------------------------


def test_the_bus_derives_the_pose() -> None:
    from kai.backend.device import Device

    device = Device()
    state = device.update(emotion="happy", attention="user")
    assert state.expression == "happy"
    assert (state.yaw, state.pitch) == GAZE[Attention.USER]


def test_thinking_moves_the_expression_without_being_asked() -> None:
    """Nothing posts an expression. It follows from the activity, which is the
    point - a writer that could set it directly would be a second opinion about
    the same face."""
    from kai.backend.device import Device

    device = Device()
    assert device.update(activity="thinking").expression == THINKING_EXPRESSION
    assert device.update(activity="idle").expression == "neutral"


def test_a_tracker_still_wins_over_the_controller() -> None:
    """Raw angles are a measurement; an attention is a guess about where
    something probably is. `update` applies the guess first and the measurement
    second, so a face tracker is not fought by a controller that has never
    looked at anything."""
    from kai.backend.device import Device

    device = Device()
    state = device.update(attention="user", yaw=-0.4)
    assert state.yaw == -0.4
    assert state.attention == "user"


def test_an_unchanged_attention_does_not_restamp_the_gaze() -> None:
    """Recomputing on every update would stamp the controller's idea over a
    tracker's measurement thirty times a second."""
    from kai.backend.device import Device

    device = Device()
    device.update(attention="user")
    device.update(yaw=-0.4)
    assert device.update(activity="speaking").yaw == -0.4


def test_an_unknown_attention_is_refused() -> None:
    from kai.backend.device import Device

    with pytest.raises(ValueError, match="attention must be one of"):
        Device().update(attention="the_moon")


def test_the_bus_and_the_controller_share_one_vocabulary() -> None:
    """A second list would be a second thing to keep in step, which is how a
    renderer ends up with an attention it cannot place."""
    from kai.backend.device import ATTENTIONS

    assert frozenset(a.value for a in Attention) == ATTENTIONS


# -- the one producer that exists ---------------------------------------------


def test_a_turn_looks_at_the_person_and_then_stops(client) -> None:
    """`busy()` is the producer. Two things are asserted because both are
    failures: a face that never looks at you, and a face still fixed on you a
    minute after the answer finished, which reads as staring."""
    from kai.backend.device import Device

    device = Device()
    seen = []
    with device.busy():
        seen.append((device.state.attention, device.state.activity))
    seen.append((device.state.attention, device.state.activity))
    assert seen == [("user", "thinking"), ("ahead", "idle")]


def test_kais_own_business_looks_inward() -> None:
    """ "Kai is thinking" and "Kai is thinking about something you said" are
    different things for a face to show."""
    from kai.backend.device import Device

    device = Device()
    with device.busy(attention=Attention.SELF.value):
        assert device.state.attention == "self"


def test_a_chat_turn_leaves_the_device_at_rest(client) -> None:
    """End to end through the real route, because the producer being wired is
    the thing that stops this module being an interface with nobody on either
    side of it."""
    client.post("/chat", json={"prompt": "hello"})
    body = client.get("/device").json()
    assert body["activity"] == "idle"
    assert body["attention"] == "ahead"
    assert "expression" in body


# -- what a renderer is handed ------------------------------------------------


def test_the_state_carries_both_the_word_and_the_angles() -> None:
    """They are for different readers: a renderer needs the angles, anything
    reasoning about what Kai is doing needs the word."""
    from kai.backend.device import Device

    body = Device().update(attention="screen").as_dict()
    assert body["attention"] == "screen"
    assert body["gaze"] == {
        "yaw": GAZE[Attention.SCREEN][0],
        "pitch": GAZE[Attention.SCREEN][1],
    }


def test_the_view_names_where_kai_is_looking(client) -> None:
    """A page showing only radians cannot say whether that is a glance or a
    stare."""
    page = client.get("/device/view").text
    assert 'id="attention"' in page
    assert 'id="expression"' in page
    assert '"at you"' in page or "at you" in page


def test_expression_cannot_be_posted(client) -> None:
    """Derived, so there is no writer for it. A body naming one is rejected
    rather than quietly ignored - silently dropping a field a caller believed
    in is how two components end up disagreeing about one face."""
    response = client.post("/device", json={"expression": "happy"})
    assert response.status_code == 422


def test_attention_can_be_posted(client) -> None:
    response = client.post("/device", json={"attention": "screen"})
    assert response.status_code == 200
    assert response.json()["attention"] == "screen"
    assert response.json()["gaze"]["pitch"] == GAZE[Attention.SCREEN][1]


def test_the_pose_is_serialisable() -> None:
    """It crosses a process boundary to reach a renderer."""
    pose = Pose(
        emotion="happy", expression="happy", yaw=0.0, pitch=0.05, activity="speaking"
    )
    assert pose.as_dict()["gaze"] == {"yaw": 0.0, "pitch": 0.05}
