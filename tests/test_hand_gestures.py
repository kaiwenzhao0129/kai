"""Her hands: wave, point, clap, heart, shrug, stretch, pick up, put down,
drink (2026-10-01)."""

from __future__ import annotations

import re

import pytest

from kai.backend.device import GESTURES, MOTIONS, MOVES, Device
from kai.backend.mood import MOTION_PREAMBLE, Stripper, split_all


def _stream(fragments, *, loose=False):
    stripper = Stripper(loose=loose)
    out = "".join(stripper.feed(f) for f in fragments) + stripper.flush()
    return out, stripper


def test_every_gesture_is_a_motion_and_named_in_the_preamble() -> None:
    assert set(GESTURES) <= set(MOTIONS) and set(MOVES) <= set(MOTIONS)
    assert all(f"<{name}>" in MOTION_PREAMBLE for name in GESTURES)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("<happy> <wave> Hi there!", ("happy", "wave", "Hi there!")),
        ("<wave><happy>Hi!", ("happy", "wave", "Hi!")),
        ("<pickup> Let me grab that.", (None, "pickup", "Let me grab that.")),
        ("Point taken. You win.", (None, None, "Point taken. You win.")),
        (
            "Heart: that is what it takes.",
            (None, None, "Heart: that is what it takes."),
        ),
        ("Wave.  Hello.", (None, None, "Wave.  Hello.")),
    ],
)
def test_hand_markers_are_read_but_never_from_a_bare_word(raw, expected) -> None:
    assert split_all(raw) == expected


def test_a_streamed_hand_marker_is_stripped() -> None:
    out, stripper = _stream(["<rel", "axed> <dr", "ink> Mm, ", "good coffee."])
    assert (stripper.mood, stripper.motion, out) == (
        "relaxed",
        "drink",
        "Mm, good coffee.",
    )


@pytest.mark.parametrize(
    ("text", "motion"),
    [
        ("Hey! *waves at you* Over here.", "wave"),
        ("*picks up the mug* Coffee?", "pickup"),
        ("*takes a sip* Perfect.", "drink"),
        ("*sets it down on the table*", "putdown"),
        ("*puts the book down*", "putdown"),
        ("*claps* Bravo!", "clap"),
        ("*shrugs* Who knows.", "shrug"),
        ("*stretches her arms* Long day.", "stretch"),
        ("*points at the screen*", "point"),
        ("*makes a heart with her hands*", "heart"),
        ("*walks over and waves*", "wave"),
        ("*sits down beside you*", "sit"),
    ],
)
def test_the_roleplay_model_moves_her_hands_from_its_asterisks(text, motion) -> None:
    _, stripper = _stream([text], loose=True)
    assert stripper.motion == motion


def test_a_mid_reply_hand_tag_moves_her_too() -> None:
    out, stripper = _stream(["Sure thing. <wave> Bye for now!"], loose=True)
    assert (out, stripper.motion) == ("Sure thing. Bye for now!", "wave")


def test_the_device_carries_a_gesture() -> None:
    device = Device()
    assert device.update(motion="wave").motion == "wave"
    with pytest.raises(ValueError):
        device.update(motion="thumbsup")


def test_the_hands_row_reaches_the_device(client) -> None:
    for name in GESTURES:
        body = client.put("/device/motion", json={"motion": name})
        assert body.status_code == 200 and body.json()["motion"] == name
    assert client.put("/device/motion", json={"motion": "fly"}).status_code == 422


def test_the_page_knows_the_same_gestures(client) -> None:
    js = client.get("/avatar/gestures.js").text
    listed = re.search(r"export const GESTURES = \[(.*?)\];", js, re.S)
    assert listed is not None
    assert tuple(re.findall(r'"(\w+)"', listed.group(1))) == GESTURES
    body = client.get("/avatar/body.js").text
    assert 'from "./gestures.js"' in body and "Hands" in body


# -- she knows what her body is doing ----------------------------------------------


def test_her_body_is_told_to_her_while_it_is_doing_something() -> None:
    device = Device()
    assert device.body_context() == ""
    device.update(motion="pickup")
    device.update(motion="wave")  # still holding it
    assert "holding something" in device.body_context()
    device.update(motion="sit")
    line = device.body_context()
    assert "sitting" in line and "holding" in line
    device.update(motion="putdown")
    device.update(motion="stand")
    assert device.body_context() == ""


def test_the_body_line_reaches_her_context(client) -> None:
    from kai.backend.deps import get_grounding

    client.put("/device/motion", json={"motion": "pickup"})
    request = type("R", (), {"app": client.app})()
    grounding = get_grounding(request)
    assert "holding something" in grounding.device.body_context()


@pytest.mark.parametrize("motion", ["feed", "hug"])
def test_consuming_or_putting_down_for_a_hug_leaves_empty_hands(motion):
    device = Device()
    device.update(motion="drink")
    assert "holding" in device.body_context()
    device.update(motion=motion)
    assert "holding" not in device.body_context()


def test_a_long_action_still_moves_her() -> None:
    text = (
        "*Picks up a cup of brown sugar black tea latte and takes a slow, "
        "appreciative sip.* Mmm."
    )
    _, stripper = _stream([text])
    assert stripper.motion == "drink"


# -- a move and a gesture in one reply -------------------------------------------------


def test_a_reply_can_move_her_and_her_hands() -> None:
    from kai.backend.routes.chat import _move

    sent = []
    device = type("D", (), {"update": lambda self, motion: sent.append(motion)})()
    _, stripper = _stream(["<sit> Sure thing. *Picks up the cup* And ", "*waves*"])
    assert stripper.motions == ["sit", "pickup", "wave"]
    done: set[str] = set()
    _move(device, stripper, done)
    _move(device, stripper, done)  # every fragment calls it: nothing twice
    assert sent == ["sit", "pickup"]


def test_put_down_without_its_space_is_still_put_down() -> None:
    _, stripper = _stream(["Alright. *Putsdown the object gently.*"])
    assert stripper.motion == "putdown"
