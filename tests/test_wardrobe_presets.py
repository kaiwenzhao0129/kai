"""Saved looks per outfit set."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import cookie_value
from kai.backend.wardrobe_presets import PresetError, WardrobePresets
from kai.brain import Brain

SWAN = {
    "version": 1,
    "variant": "white",
    "parts": {"Harness": False},
    "body": {"bun": False},
    "accessories": {"softlonghair": "pink"},
}


def test_a_look_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "presets.json"
    WardrobePresets(path).save("swan", SWAN)
    assert WardrobePresets(path).get("swan") == SWAN


def test_a_look_is_forgotten(tmp_path: Path) -> None:
    presets = WardrobePresets(tmp_path / "p.json")
    presets.save("swan", SWAN)
    assert presets.delete("swan") is True
    assert presets.delete("swan") is False
    assert presets.all() == {}


@pytest.mark.parametrize("set_id", ["", "../etc", "a b", "x" * 65])
def test_only_a_set_id_is_a_key(tmp_path: Path, set_id: str) -> None:
    with pytest.raises(PresetError, match="set id"):
        WardrobePresets(tmp_path / "p.json").save(set_id, SWAN)


def test_a_look_is_small(tmp_path: Path) -> None:
    with pytest.raises(PresetError, match="bytes"):
        WardrobePresets(tmp_path / "p.json").save("swan", {"junk": "x" * 20_000})


def test_a_damaged_file_costs_the_looks_not_the_page(tmp_path: Path) -> None:
    path = tmp_path / "p.json"
    path.write_text("{not json", encoding="utf-8")
    assert WardrobePresets(path).all() == {}


def test_fields_added_later_are_kept_as_given(tmp_path: Path) -> None:
    """The backend does not know what a look is made of - the page does."""
    presets = WardrobePresets(tmp_path / "p.json")
    later = {**SWAN, "glasses": {"on": True, "tint": "rose"}}
    assert presets.save("swan", later)["glasses"] == {"on": True, "tint": "rose"}


@pytest.fixture
def client(config, adapter, memory, personality, planner, diary, tmp_path):
    secret = "a-token-for-this-test"
    app = create_app(
        config=replace(
            config,
            data_dir=tmp_path,
            backend=replace(config.backend, auth_token=secret),
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c, secret


def test_the_page_keeps_looks_with_its_cookie(client) -> None:
    c, secret = client
    assert c.get("/wardrobe/presets").status_code == 401
    c.cookies.set("kai_diary", cookie_value(secret))
    assert c.put("/wardrobe/presets/swan", json=SWAN).status_code == 200
    assert c.get("/wardrobe/presets").json() == {"swan": SWAN}
    assert c.put("/wardrobe/presets/..%2Fx", json=SWAN).status_code in (401, 404, 422)
    assert c.put("/wardrobe/presets/swan", json=[1, 2]).status_code == 422
    assert c.delete("/wardrobe/presets/swan").json() == {"removed": True}


def test_the_scripts_are_served(client) -> None:
    c, secret = client
    c.cookies.set("kai_diary", cookie_value(secret))
    js = c.get("/avatar/wardrobe/presets.js")
    assert js.status_code == 200 and "registerField" in js.text
    page = c.get("/avatar/kai-avatar.js").text
    assert "setFraming" in page and "createPresets" in page
