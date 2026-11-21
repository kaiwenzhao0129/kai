"""Track B: the canvas - the board beside the avatar and the scene behind it."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import cookie_value
from kai.backend.device import Device
from kai.backend.personas import PersonaService
from kai.brain import Brain
from kai.canvas import COLORS, Canvas, CanvasError
from kai.errors import ConfigError
from kai.memory import Memory
from kai.personality import Personality
from kai.personality.models import Profile
from kai.personas import Personas, load_package
from kai.tools.base import Permission
from kai.tools.builtin.canvas import ClearCanvas, SetScene, ShowOnCanvas, canvas_tools


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def canvas(clock: Clock) -> Canvas:
    return Canvas(clock=clock)


# -- the board ---------------------------------------------------------------------


def test_things_fill_the_free_places_then_replace_the_oldest(canvas, clock) -> None:
    for title in ("one", "two", "three"):
        canvas.show("note", title)
        clock.now += 1
    assert [i["slot"] for i in canvas.snapshot()["items"]] == ["left", "right", "top"]
    canvas.show("note", "four")
    by_slot = {i["slot"]: i["title"] for i in canvas.snapshot()["items"]}
    assert by_slot == {"left": "four", "right": "two", "top": "three"}


def test_an_asked_for_place_is_used(canvas) -> None:
    canvas.show("note", "first")
    item = canvas.show("note", "on top", slot="TOP")
    assert item.slot == "top"
    with pytest.raises(CanvasError, match="slot"):
        canvas.show("note", "x", slot="middle")


def test_a_note_is_split_trimmed_and_cut_to_fit(canvas) -> None:
    item = canvas.show("note", "Shopping", lines="- eggs; milk\n\n* bread")
    assert item.lines == ("eggs", "milk", "bread")
    long = canvas.show("note", "x" * 200, lines=[f"line {i}" for i in range(20)])
    assert len(long.title) == 60 and long.title.endswith("…")
    assert len(long.lines) == 8
    with pytest.raises(CanvasError, match="title or some lines"):
        canvas.show("note", "  ", lines="")


def test_a_timer_counts_down_relative_to_now(canvas, clock) -> None:
    canvas.show("timer", "", seconds=300)
    clock.now += 60
    (timer,) = canvas.snapshot()["items"]
    assert timer["title"] == "5 min"
    assert timer["remaining_s"] == 240 and timer["total_s"] == 300
    # Done, and still shown for a little while so "it's done" is seen.
    clock.now += 300
    assert canvas.snapshot()["items"][0]["remaining_s"] == 0
    clock.now += 121
    assert canvas.snapshot()["items"] == []


@pytest.mark.parametrize("seconds", [None, 0, -5, 90_000])
def test_a_timer_needs_a_sensible_length(canvas, seconds) -> None:
    with pytest.raises(CanvasError, match="timer"):
        canvas.show("timer", "tea", seconds=seconds)


def test_a_shape_takes_a_named_or_hex_colour(canvas) -> None:
    assert (
        canvas.show("shape", "", shape="Torus", color="green").color == COLORS["green"]
    )
    assert canvas.show("shape", "", color="#123abc").shape == "cube"
    with pytest.raises(CanvasError, match="shape"):
        canvas.show("shape", "", shape="dodecahedron")
    with pytest.raises(CanvasError, match="color"):
        canvas.show("shape", "", color="javascript:alert(1)")


def test_notes_expire_on_their_own(canvas, clock) -> None:
    canvas.show("note", "later")
    clock.now += 15 * 60 - 1
    assert canvas.snapshot()["items"][0]["expires_in_s"] == 1
    clock.now += 2
    assert canvas.snapshot()["items"] == []


def test_clearing_and_scenes_bump_the_revision_only_on_change(canvas) -> None:
    assert canvas.clear() == 0 and canvas.revision == 0
    canvas.show("note", "a")
    canvas.show("note", "b")
    assert canvas.clear("left") == 1
    assert canvas.clear("left") == 0
    assert canvas.clear() == 1
    assert canvas.set_scene("night") is True
    assert canvas.set_scene("night") is False
    assert canvas.revision == 5
    with pytest.raises(CanvasError, match="scene"):
        canvas.set_scene("beach")


def test_describe_is_one_line_for_the_model(canvas) -> None:
    assert canvas.describe() == "The board is empty (scene: indoor)."
    canvas.show("timer", "tea", seconds=60)
    assert canvas.describe() == "On the board (scene: indoor): left: timer 'tea'."


# -- the device bus carries the revision, not the board ----------------------------


def test_a_change_reaches_the_device_state() -> None:
    device = Device()
    canvas = Canvas(on_change=lambda revision: device.update(canvas=revision))
    canvas.show("note", "hello")
    assert device.state.canvas == 1
    assert device.state.as_dict()["canvas"] == 1
    assert "hello" not in str(device.state.as_dict())


def test_a_failing_listener_does_not_fail_the_writer() -> None:
    def broken(_: int) -> None:
        raise RuntimeError("no page")

    canvas = Canvas(on_change=broken)
    assert canvas.show("note", "still shown").title == "still shown"


# -- the tools ------------------------------------------------------------------------


def test_the_tools_are_read_and_only_exist_with_a_board(canvas) -> None:
    tools = canvas_tools(canvas)
    assert {t.name for t in tools} == {"show", "clear_canvas", "set_scene"}
    assert all(t.permission is Permission.READ for t in tools)
    assert canvas_tools(None) == ()


def test_show_puts_a_timer_up_and_says_so(canvas) -> None:
    result = ShowOnCanvas(canvas).run({"kind": "timer", "title": "tea", "minutes": 3})
    assert result.ok and "counting down" in result.output
    assert canvas.snapshot()["items"][0]["total_s"] == 180


def test_show_refuses_what_it_cannot_draw_without_raising(canvas) -> None:
    result = ShowOnCanvas(canvas).run({"kind": "timer"})
    assert not result.ok and "timer" in result.output
    result = ShowOnCanvas(canvas).run({"kind": "video", "title": "x"})
    assert not result.ok and "kind" in result.output


def test_clear_and_scene_tools(canvas) -> None:
    ShowOnCanvas(canvas).run({"kind": "note", "title": "x", "slot": "right"})
    assert ClearCanvas(canvas).run({"slot": "left"}).output == (
        "Nothing was on the left of the board."
    )
    assert ClearCanvas(canvas).run({}).output == "Cleared the board."
    assert SetScene(canvas).run({"scene": "room"}).output == "The scene is now room."
    assert canvas.scene == "room"


# -- personas bring their scene ------------------------------------------------------

MANIFEST = """
id = "{id}"
[prompt]
system = "You are {id}."
{canvas}
"""


def _package(root: Path, pid: str, canvas: str = "") -> Path:
    directory = root / pid
    directory.mkdir(parents=True)
    (directory / "persona.toml").write_text(
        MANIFEST.format(id=pid, canvas=canvas), encoding="utf-8"
    )
    return directory


def test_a_package_names_its_scene(tmp_path: Path) -> None:
    assert (
        load_package(_package(tmp_path, "rin", '[canvas]\nscene = "Night"')).scene
        == "night"
    )
    assert load_package(_package(tmp_path, "kaede")).scene is None
    with pytest.raises(ConfigError, match="canvas.scene"):
        load_package(_package(tmp_path, "bad", '[canvas]\nscene = "beach"'))


def test_a_switch_changes_the_scene_and_keeps_the_board(tmp_path: Path) -> None:
    root = tmp_path / "personas"
    _package(root, "rin", '[canvas]\nscene = "night"')
    memory = Memory.in_memory()
    board = Canvas()
    service = PersonaService(
        Personas(root, tmp_path / "active"),
        Personality(Profile(name="Kai", role="a companion")),
        None,
        Device(),
        memory,
        "/workspace/personas",
        canvas=board,
    )
    try:
        board.show("timer", "tea", seconds=60)
        service.activate("rin")
        assert board.scene == "night"
        assert len(board.snapshot()["items"]) == 1  # the timer kept running
        service.activate("kai")
        assert board.scene == "indoor"
    finally:
        memory.close()


# -- over HTTP ------------------------------------------------------------------------


@pytest.fixture
def secret_client(config, adapter, memory, personality, planner, diary):
    secret = "a-token-for-this-test"
    app = create_app(
        config=replace(config, backend=replace(config.backend, auth_token=secret)),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, secret


def test_the_board_over_http(secret_client) -> None:
    client, secret = secret_client
    auth = {"Authorization": f"Bearer {secret}"}
    shown = client.post(
        "/canvas/items",
        json={"kind": "note", "title": "Steps", "lines": ["one", "two"]},
        headers=auth,
    )
    assert shown.status_code == 200
    assert shown.json()["items"][0]["lines"] == ["one", "two"]
    assert client.get("/device", headers=auth).json()["canvas"] == 1

    bad = client.post("/canvas/items", json={"kind": "note"}, headers=auth)
    assert bad.status_code == 422

    assert (
        client.put("/canvas/scene", json={"scene": "room"}, headers=auth).json()[
            "scene"
        ]
        == "room"
    )
    assert (
        client.put("/canvas/scene", json={"scene": "moon"}, headers=auth).status_code
        == 422
    )
    assert client.delete("/canvas/items/left", headers=auth).json()["items"] == []


def test_the_cookie_reads_and_tidies_the_board_but_cannot_write_on_it(
    secret_client,
) -> None:
    client, secret = secret_client
    auth = {"Authorization": f"Bearer {secret}"}
    client.post("/canvas/items", json={"kind": "note", "title": "hi"}, headers=auth)
    assert client.get("/canvas").status_code == 401

    client.cookies.set("kai_diary", cookie_value(secret))
    assert client.get("/canvas").json()["items"][0]["title"] == "hi"
    assert client.put("/canvas/scene", json={"scene": "night"}).status_code == 200
    assert client.delete("/canvas/items/left").status_code == 200
    assert client.delete("/canvas").status_code == 200
    assert (
        client.post("/canvas/items", json={"kind": "note", "title": "x"}).status_code
        == 401
    )
    assert client.put("/canvas/items/left").status_code == 401


def test_kai_is_offered_the_canvas_tools(secret_client) -> None:
    client, secret = secret_client
    names = {
        t["name"]
        for t in client.get(
            "/tools", headers={"Authorization": f"Bearer {secret}"}
        ).json()
    }
    assert {"show", "clear_canvas", "set_scene"} <= names


def test_the_canvas_scripts_are_served(secret_client) -> None:
    client, secret = secret_client
    client.cookies.set("kai_diary", cookie_value(secret))
    for path in ("/avatar/canvas/canvas.js", "/avatar/canvas/scenes.js"):
        response = client.get(path)
        assert response.status_code == 200, path
    assert "kai-canvas" in client.get("/avatar/kai-avatar.js").text


def test_a_running_timer_is_not_replaced_for_being_in_the_way(canvas, clock) -> None:
    """2026-09-28: "show me a red cube" with a tea timer on the left made the
    model name `left`, and the timer vanished mid-count."""
    canvas.show("timer", "tea", seconds=300)
    assert canvas.show("shape", "cube", slot="left").slot == "right"
    clock.now += 1
    canvas.show("note", "a")  # top: the board is full now
    clock.now += 1
    # Full: the oldest thing that is not a running timer makes room.
    assert canvas.show("note", "b", slot="left").slot == "right"
    kinds = {i["slot"]: i["kind"] for i in canvas.snapshot()["items"]}
    assert kinds == {"left": "timer", "right": "note", "top": "note"}
    # Once it has rung, it is fair game.
    clock.now += 300
    assert canvas.show("note", "c", slot="left").slot == "left"
