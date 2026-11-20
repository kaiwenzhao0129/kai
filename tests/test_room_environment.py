"""Optional environment asset serving and asynchronous backdrop ownership."""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.backend.auth import cookie_value
from kai.brain import Brain
from kai.canvas import SCENES


def test_environment_asset_uses_existing_avatar_auth(
    monkeypatch, tmp_path, config, adapter, memory, personality, planner, diary
):
    assets = tmp_path / "environments"
    assets.mkdir()
    (assets / "cozy-room-v1.glb").write_bytes(b"GLB-PROBE")
    (assets / "kai-main-room-v2.glb").write_bytes(b"MAIN-ROOM-PROBE")
    monkeypatch.setenv("KAI_AVATAR_DIR", str(tmp_path))
    secret = "room-test-token"
    app = create_app(
        config=replace(config, backend=replace(config.backend, auth_token=secret)),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app) as client:
        url = "/avatar/environments/cozy-room-v1.glb"
        assert client.get(url).status_code == 401
        r = client.get(url, headers={"Authorization": "Bearer " + secret})
        assert r.status_code == 200 and r.content == b"GLB-PROBE"
        assert r.headers["cache-control"] == "no-cache"
        client.cookies.set("kai_diary", cookie_value(secret))
        assert client.get(url).content == b"GLB-PROBE"
        assert (
            client.get("/avatar/environments/kai-main-room-v2.glb").content
            == b"MAIN-ROOM-PROBE"
        )
        assert client.post(url).status_code == 401
        assert (
            client.get(
                "/avatar/environments/missing.glb",
                headers={"Authorization": "Bearer " + secret},
            ).status_code
            == 404
        )
    assert {"room", "cozy", "indoor"}.issubset(SCENES)


def test_late_room_load_is_disposed_and_missing_asset_keeps_fallback():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    source = (
        Path(__file__).parents[1] / "src/kai/backend/avatar/canvas/room-asset.js"
    ).read_text()
    source = source.replace(
        'import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";',
        "class GLTFLoader {}",
    )
    source = source.replace(
        'import { deepDispose as releaseRoom } from "../wardrobe/dispose.js";',
        "const released=[]; const releaseRoom=o=>released.push(o);",
    )
    harness = r"""
import assert from 'node:assert/strict';
const events=[];
globalThis.window={dispatchEvent:e=>events.push(e.detail.state)};
globalThis.CustomEvent=class {constructor(name,options){this.detail=options.detail}};
const group=()=>({userData:{},children:[],
  traverse(fn){fn(this);this.children.forEach(c=>c.traverse(fn))},
  add(o){this.children.push(o)},remove(o){this.children=this.children.filter(c=>c!==o)}});
let success,fail;
const loader={load(url,onLoad,progress,onError){success=onLoad;fail=onError}};
const a=group(), original=group();a.add(original);
loadRoomAsset({group:a,tick(){}},loader);
fail();assert.equal(a.userData.roomAssetState,'fallback');
assert.equal(events.at(-1),'fallback');
assert.equal(a.children[0],original);
a.userData.cancelRoomLoad();
const late=group();success({scene:late});
assert(released.includes(late));assert.equal(a.children[0],original);
const b=group(), old=group();b.add(old);
loadRoomAsset({group:b,tick(){}},loader);
const fresh=group();success({scene:fresh});
assert.equal(b.userData.roomAssetState,'ready');
assert.equal(events.at(-1),'ready');
assert.equal(b.children.length,1);assert.equal(b.children[0],fresh);
assert(released.includes(old));
b.userData.releaseRoom();assert(released.includes(b));
// A stalled transfer must leave an interactive fallback and ignore late data.
const c=group();c.add(group());
loadRoomAsset({group:c,tick(){}},loader,{scene:'indoor',timeoutMs:5});
await new Promise(resolve=>setTimeout(resolve,15));
assert.equal(c.userData.roomAssetState,'fallback');
const tardy=group();success({scene:tardy});
assert(released.includes(tardy));assert.notEqual(c.children[0],tardy);
"""
    r = subprocess.run(
        [node, "--input-type=module", "-"],
        input=source + harness,
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert r.returncode == 0, r.stderr
