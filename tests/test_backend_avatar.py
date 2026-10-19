"""Module 35: the 3D companion, served by Kai itself.

The whole point of moving the avatar off its throwaway static server and onto the
backend is origin: only then do its `/device/stream` feed and the browser
microphone share the one secure origin they both need. So the tests that matter
are that the page and its scripts actually serve, that the large model files come
from the out-of-git asset dir rather than the package, and that the read-only
cookie reaches all of it and still cannot write.
"""

from __future__ import annotations

import gzip
from dataclasses import replace

from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.backend.auth import cookie_value
from kai.brain import Brain


def test_scripts_are_revalidated_not_heuristically_cached(client):
    """With no Cache-Control, browsers kept an old outfits.js across reloads
    (2026-09-27). `no-cache` means: use it, but check with the server first."""
    for path in ("/avatar/", "/avatar/kai-avatar.js", "/avatar/wardrobe/outfits.js"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "no-cache", path


def test_the_page_and_scripts_are_served(client):
    """The source half of the mount: index.html and the ES modules beside it."""
    page = client.get("/avatar/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "kai-avatar.js" in page.text

    js = client.get("/avatar/kai-avatar.js")
    assert js.status_code == 200
    assert "setKaiState" in js.text
    # Idle rhythm by mood, and turning her around in the wardrobe (2026-09-29).
    assert "const IDLE = {" in js.text and "setOrbit" in js.text

    # The wardrobe lives in a subdirectory; a broken relative import would 404.
    wardrobe = client.get("/avatar/wardrobe/wardrobe.js")
    assert wardrobe.status_code == 200
    assert "class Wardrobe" in wardrobe.text

    catalog = client.get("/avatar/kai-catalog.js")
    assert catalog.status_code == 200
    assert "KAI_CATALOG" in catalog.text


def test_the_character_screen_has_touch_layout_and_control_buttons(client):
    page = client.get("/avatar/")
    assert page.status_code == 200
    assert 'id="show-hud"' in page.text
    assert 'id="hide-hud"' in page.text
    assert 'href="/" aria-label="Switch to chat and status layout"' in page.text
    assert "min-height: 48px" in page.text
    assert "inset: 0 0 84px" in page.text
    assert page.text.index("if (!attachWardrobeSpace())") < page.text.index(
        "const avatar = await boot"
    )


def test_models_come_from_the_asset_dir_not_the_package(
    monkeypatch, tmp_path, config, adapter, memory, personality, planner, diary
):
    """A VRM is a large binary and must never be in git. It is served from
    KAI_AVATAR_DIR/avatars, and that mount takes precedence over the package so
    `/avatar/avatars/...` resolves to the asset dir even though `/avatar` is also
    mounted."""
    (tmp_path / "avatars" / "manuka").mkdir(parents=True)
    (tmp_path / "avatars" / "manuka" / "MANUKA.vrm").write_bytes(b"VRM-PROBE")
    monkeypatch.setenv("KAI_AVATAR_DIR", str(tmp_path))

    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        got = client.get("/avatar/avatars/manuka/MANUKA.vrm")
        assert got.status_code == 200
        assert got.content == b"VRM-PROBE"


def test_models_are_cached_but_scripts_are_not(
    monkeypatch, tmp_path, config, adapter, memory, personality, planner, diary
):
    """Load time: a returning device should not re-fetch a large model it already
    has, so the model carries a max-age. The scripts must NOT, or a deploy would be
    pinned in caches for a week - they are served by a plain StaticFiles."""
    (tmp_path / "avatars" / "manuka").mkdir(parents=True)
    (tmp_path / "avatars" / "manuka" / "MANUKA.vrm").write_bytes(b"VRM-PROBE")
    monkeypatch.setenv("KAI_AVATAR_DIR", str(tmp_path))

    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        model = client.get("/avatar/avatars/manuka/MANUKA.vrm")
        assert model.status_code == 200
        assert "max-age=" in model.headers.get("cache-control", "")

        script = client.get("/avatar/kai-avatar.js")
        assert script.status_code == 200
        assert "max-age=" not in script.headers.get("cache-control", "")


def test_a_precompressed_model_is_served_gzipped(
    monkeypatch, tmp_path, config, adapter, memory, personality, planner, diary
):
    """Load time: a VRM is mostly zero-ish morph-target deltas and gzips ~4x. If a
    sibling .gz exists and the client accepts gzip, serve that with
    Content-Encoding: gzip; the browser inflates it to the exact original. Distinct
    raw/gz bytes here prove which path served (the client transparently inflates)."""
    d = tmp_path / "avatars" / "manuka"
    d.mkdir(parents=True)
    (d / "MANUKA.vrm").write_bytes(b"RAW-MODEL-BYTES")
    (d / "MANUKA.vrm.gz").write_bytes(gzip.compress(b"INFLATED-MODEL-BYTES"))
    monkeypatch.setenv("KAI_AVATAR_DIR", str(tmp_path))

    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        url = "/avatar/avatars/manuka/MANUKA.vrm"
        served = client.get(url, headers={"Accept-Encoding": "gzip"})
        assert served.status_code == 200
        assert (
            served.content == b"INFLATED-MODEL-BYTES"
        )  # the .gz was served + inflated

        raw = client.get(url, headers={"Accept-Encoding": "identity"})
        assert raw.status_code == 200
        assert raw.content == b"RAW-MODEL-BYTES"  # no gzip -> the plain file


def test_a_missing_asset_dir_does_not_break_startup(
    monkeypatch, tmp_path, config, adapter, memory, personality, planner, diary
):
    """Static assets: a host with no models still serves the page. The models
    mount is skipped rather than raising, so the backend comes up regardless."""
    monkeypatch.setenv("KAI_AVATAR_DIR", str(tmp_path / "nowhere"))
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/avatar/kai-avatar.js").status_code == 200
        assert client.get("/avatar/avatars/manuka/MANUKA.vrm").status_code == 404


def test_a_cookie_reads_the_avatar_and_cannot_post(
    monkeypatch, tmp_path, config, adapter, memory, personality, planner, diary
):
    """The face rides on the same read-only cookie as `/companion`: it loads the
    scripts and the model, and - like everywhere else - it cannot write."""
    (tmp_path / "avatars").mkdir(parents=True)
    (tmp_path / "avatars" / "probe.vrm").write_bytes(b"VRM-PROBE")
    monkeypatch.setenv("KAI_AVATAR_DIR", str(tmp_path))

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
        # No credential at all: even the presentation assets are behind the port.
        assert client.get("/avatar/kai-avatar.js").status_code == 401

        client.cookies.set("kai_diary", cookie_value(secret))
        assert client.get("/avatar/kai-avatar.js").status_code == 200
        assert client.get("/avatar/avatars/probe.vrm").status_code == 200
        # The read cookie stops at reading: a POST under /avatar is not a write it
        # is allowed to make, the same gate that stands between talking and doing.
        assert client.post("/avatar/kai-avatar.js").status_code == 401


def test_every_emotion_has_an_idle_rhythm() -> None:
    """`IDLE` in kai-avatar.js paces breathing and glances by mood. An emotion
    the device can send with no row there would idle as neutral - quietly, which
    is the drift a test is for."""
    import re as _re
    from pathlib import Path as _Path

    from kai.backend.device import EMOTIONS

    source = (
        _Path(__file__).resolve().parent.parent / "src/kai/backend/avatar/kai-avatar.js"
    ).read_text(encoding="utf-8")
    table = source.split("const IDLE = {", 1)[1].split("};", 1)[0]
    rows = set(_re.findall(r"^\s*([a-z]+):", table, _re.M))
    assert rows == set(EMOTIONS)
