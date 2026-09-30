"""Phase 6, track 3: a body that can be patted, asked to move, and stood in
front of more places."""

from __future__ import annotations

import pytest

from kai.backend.device import MOTIONS, Device, Touches
from kai.backend.mood import MOTION_PREAMBLE, Stripper, split, split_all
from kai.canvas import SCENES

# -- movement markers ----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("<happy> <sit> Sure thing.", ("happy", "sit", "Sure thing.")),
        ("<sit> <happy> Sure thing.", ("happy", "sit", "Sure thing.")),
        ("<relaxed><closer>Better?", ("relaxed", "closer", "Better?")),
        ("<walk> Stretching my legs.", (None, "walk", "Stretching my legs.")),
        ("Sit. Alright - what is it?", (None, "sit", "Alright - what is it?")),
        ("closer  \nSure thing.", (None, "closer", "Sure thing.")),
        ("stand  \nwalk  \nAlright, a stroll.", (None, "walk", "Alright, a stroll.")),
        ("<relaxed> back\nGiving you room.", ("relaxed", "back", "Giving you room.")),
        ("<happy> Just an answer.", ("happy", None, "Just an answer.")),
        ("Stand by me is a good film.", (None, None, "Stand by me is a good film.")),
        ("Sitting here is nice.", (None, None, "Sitting here is nice.")),
        ("Back in a minute.", (None, None, "Back in a minute.")),
    ],
)
def test_a_movement_marker_is_read_beside_the_mood(raw, expected) -> None:
    assert split_all(raw) == expected


@pytest.mark.parametrize(
    "fragments",
    [
        ["<hap", "py> <s", "it> Sure", " thing."],
        ["<sit>", " <happy>", " Sure thing."],
        ["<happy>", " ", "Sit", ". ", "Sure thing."],
        ["<happy> stand", "  \n", "sit  ", "\nSure thing."],
    ],
)
def test_the_stream_strips_both_markers(fragments) -> None:
    stripper = Stripper()
    out = "".join(stripper.feed(f) for f in fragments) + stripper.flush()
    assert (stripper.mood, stripper.motion, out.strip()) == (
        "happy",
        "sit",
        "Sure thing.",
    )


def test_the_stream_leaves_an_ordinary_opening_alone() -> None:
    stripper = Stripper()
    out = "".join(stripper.feed(f) for f in ["Sit", "ting here", " is nice."])
    assert (stripper.motion, out + stripper.flush()) == (None, "Sitting here is nice.")


def test_a_mood_written_as_a_word_and_a_full_stop_is_a_marker() -> None:
    """Seen with the movement preamble on: "Relaxed. Did you know..."."""
    assert split("Relaxed. Did you know?") == ("relaxed", "Did you know?")
    assert split("Relaxed.") == (None, "Relaxed.")


def test_the_preamble_names_every_motion() -> None:
    assert all(f"<{name}>" in MOTION_PREAMBLE for name in MOTIONS)


# -- the device carries it --------------------------------------------------------


def test_the_same_motion_twice_is_two_motions() -> None:
    device = Device()
    first = device.update(motion="walk")
    second = device.update(motion="walk")
    assert (first.motion, second.motion) == ("walk", "walk")
    assert second.moved == first.moved + 1
    with pytest.raises(ValueError):
        device.update(motion="fly")


def test_the_move_row_reaches_the_device(client) -> None:
    body = client.put("/device/motion", json={"motion": "sit"}).json()
    assert body["motion"] == "sit" and body["moved"] == 1
    assert client.get("/device").json()["motion"] == "sit"
    assert client.put("/device/motion", json={"motion": "fly"}).status_code == 422


# -- a pat on the head ---------------------------------------------------------------


def test_a_pat_makes_her_happy_and_is_known_next_turn(client) -> None:
    assert client.post("/device/touch", json={"where": "head"}).json() == {
        "felt": True,
        "emotion": "happy",
    }
    assert client.get("/device").json()["emotion"] == "happy"
    assert client.get("/personality").json()["layers"]["dynamic"]["mood"] == "happy"
    assert "patted your head" in client.app.state.touches.as_context()
    # A rub across the head is one pat, not ten.
    assert client.post("/device/touch", json={"where": "head"}).json()["felt"] is False


def test_a_touch_is_forgotten_after_a_while() -> None:
    clock = [1000.0]
    touches = Touches(now=lambda: clock[0])
    assert touches.as_context() == ""
    assert touches.touch("head", "Kaiwen") is True
    assert "Kaiwen patted your head just now" in touches.as_context()
    clock[0] += 5 * 60
    touches.touch("head", "Kaiwen")
    assert "2 times lately" in touches.as_context()
    clock[0] += 16 * 60
    assert touches.as_context() == ""


def test_the_page_may_pat_and_move_with_its_cookie() -> None:
    from kai.backend import auth

    assert "/device/touch" in auth.COOKIE_POSTS


# -- scenes ---------------------------------------------------------------------------


def test_the_new_scenes_and_auto_are_offered(client) -> None:
    assert {"sunset", "sakura", "seaside", "library", "auto"} <= set(SCENES)
    assert client.put("/canvas/scene", json={"scene": "auto"}).json()["scene"] == "auto"
    script = client.get("/avatar/canvas/scenes.js").text
    assert all(
        f"function {name}()" in script for name in ("sunset", "sakura", "seaside")
    )
    assert "sceneForHour" in script


def test_the_body_script_is_served_and_wired(client) -> None:
    body = client.get("/avatar/body.js").text
    assert "/device/touch" in body and "intersectsSphere" in body
    assert "loadMixamo" in body and "loadVrma" in body
    avatar = client.get("/avatar/kai-avatar.js").text
    assert "createBody" in avatar and "kai-motion" in avatar
