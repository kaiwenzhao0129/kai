"""Focused checks for the local companion layout and quick scene path."""

import shutil
import subprocess
from pathlib import Path

import pytest

from kai.backend.home_page import _AVATAR_JS, _JS, PAGE


def test_companion_navigation_and_chat_starters_are_present():
    for marker in (
        'id="view-room"',
        'id="view-talk"',
        'href="/avatar/" id="view-character"',
        'id="quick-scene"',
        'aria-describedby="scene-switch-status"',
    ):
        assert marker in PAGE
    assert 'starters.className = "conversation-starters"' in _JS
    assert "quickScene.disabled = true;" in _JS
    assert "await window.KaiCanvas.setScene(quickScene.value)" in _JS
    assert "say.value = button.dataset.chatStarter" in _JS
    assert "Scenes need the avatar to load" in _AVATAR_JS
    assert 'window.addEventListener("kai-canvas-unavailable"' in _JS
    assert ".settings-panel.look-open #wardrobe-dock .kai-hud.docked .body" in PAGE
    assert "#settings-panel #wardrobe-dock .kai-hud.docked .body," in PAGE


def test_room_starts_while_the_avatar_model_is_loading():
    assert _AVATAR_JS.find("onLoadProgress:") >= 0
    assert '#avatar3d.ready, #avatar3d.scene-ready { opacity: 1; }' in PAGE
    assert (
        'host.classList.toggle("scene-ready", event.detail.scene !== "plain")'
        in _AVATAR_JS
    )
    source = (Path(__file__).parents[1] /
              "src/kai/backend/avatar/kai-avatar.js").read_text(encoding="utf-8")
    boot = source.split("export async function boot(", 1)[1]
    assert boot.index('import("./canvas/canvas.js")') < boot.index("await avatar.load(")


def test_chat_surface_shows_turn_state_and_gives_input_a_full_row():
    assert 'id="conversation-status" role="status" aria-live="polite"' in PAGE
    assert ".shell.chat-open:not(.layout-vertical) .compose #say" in PAGE
    assert "flex:1 1 100%; width:100%; min-width:0;" in PAGE
    assert 'id="deep-think"' in PAGE
    assert 'retry.className = "retry-send"' in _JS
    assert "completedTurn?.route" in _JS
    assert "Reply complete" in _JS
    assert "The reply stream ended without an answer." in _JS
    assert "Keep or clear your current draft before retrying." in _JS
    assert 'id="look-once"' in PAGE


def test_retry_preserves_camera_and_reasoning_intent_and_protects_drafts():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    callback = _JS.split('retry.addEventListener("click", () => {', 1)[1].split(
        "\n    });", 1
    )[0]
    script = (
        r"""
const assert = require('node:assert/strict');
let recording = false, lookOnce = false, deepThink = false;
const prompt = 'Describe this', send = {disabled:false};
const say = {value:'', focus(){}, dispatchEvent(){}};
const cameraButton = {}, reasoningButton = {};
let submissions = [], warnings = [];
const document = {getElementById(id) {
  return id === 'compose' ? {requestSubmit(button){submissions.push(button)}} :
    id === 'look-once' ? cameraButton : reasoningButton;
}};
const setConversationStatus = message => warnings.push(message);
"""
        + "\nconst retry = () => {"
        + callback
        + r"""
};
for (const [camera, reasoning, expected] of [
  [false,false,send], [false,true,reasoningButton], [true,false,cameraButton]
]) {
  lookOnce=camera;deepThink=reasoning;say.value='';submissions=[];
  retry();assert.deepEqual(submissions,[expected]);assert.equal(say.value,prompt);
}
say.value='An unrelated draft';submissions=[];retry();
assert.equal(submissions.length,0);assert.equal(say.value,'An unrelated draft');
assert.ok(warnings.some(w=>w.includes('Keep or clear')));
say.value='';send.disabled=true;retry();assert.equal(submissions.length,0);
send.disabled=false;recording=true;retry();assert.equal(submissions.length,0);
"""
    )
    result = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_stream_reader_requires_done_and_nonblank_answer():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    helper = (
        "function parseChatStreamFrame(frame) {"
        + _JS.split("function parseChatStreamFrame(frame) {", 1)[1].split(
            'document.getElementById("compose").addEventListener', 1
        )[0]
    )
    script = (
        r"""
const assert = require('node:assert/strict');
"""
        + helper
        + r"""
const stream = (...chunks) => ({body: new ReadableStream({
  start(controller) {
    for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
    controller.close();
  }
})});
const token = 'event: token\ndata: {"text":"hello"}\n\n';
const done = 'event: done\ndata: {"route":{"node":"venus","model":"qwen3:14b"}}\n\n';
(async () => {
  const seen = [];
  const result = await readChatStream(stream(token.slice(0, 9), token.slice(9), done),
    frame => seen.push(frame.kind));
  assert.deepEqual(seen, ['token', 'done']);
  assert.deepEqual(result.route, {node:'venus', model:'qwen3:14b'});
  await assert.rejects(readChatStream(stream(token), () => {}), /before completion/);
  await assert.rejects(readChatStream(
    stream('event: token\ndata: {"text":" "}\n\n', done),
    () => {}), /without an answer/);
  await assert.rejects(readChatStream(stream(token,
    'event: error\ndata: {"hint":"model offline"}\n\n'), () => {}), /model offline/);
  assert.ok((await readChatStream(stream(
    'event: done\ndata: {"pending_tool":{"tool":"write_file"}}\n\n'),
    () => {})).pending_tool);
  const crlf = token.replaceAll('\n', '\r\n') + done.replaceAll('\n', '\r\n');
  assert.ok((await readChatStream(stream(crlf), () => {})).route);
})().catch(error => { console.error(error); process.exit(1); });
"""
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_stream_error_frames_are_not_mistaken_for_successful_empty_replies():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    helper = _JS.split("function parseChatStreamFrame(frame) {", 1)[1].split(
        'document.getElementById("compose").addEventListener', 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
function parseChatStreamFrame(frame) {"""
        + helper
        + """
assert.deepEqual(parseChatStreamFrame('event: token\\ndata: {"text":"hello"}'),
  {kind:'token',payload:{text:'hello'}});
assert.equal(parseChatStreamFrame('comment: keepalive'), null);
assert.throws(() => parseChatStreamFrame(
  'event: error\\ndata: {"error":"AdapterUnavailableError",' +
  '"hint":"Gaming PC is unavailable; try Venus."}'),
  /Gaming PC is unavailable; try Venus\\./);
"""
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_scene_change_restores_previous_scene_on_failed_write():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    source = (
        Path(__file__).parents[1] / "src/kai/backend/avatar/canvas/canvas.js"
    ).read_text(encoding="utf-8")
    function = source.split("  async function setScene(name) {", 1)[1].split(
        "\n  function renderButtons()", 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
const SCENES = ['plain','room','night'];
const shown = new Map();
const events = [], backdrops = [];
const window = { dispatchEvent: e => events.push(e.detail) };
const CustomEvent = class {
  constructor(name, options) { this.detail = options.detail; }
};
const backdrop = { set: name => backdrops.push(name) };
let sceneName = 'room', success = true, refreshed = 0;
const fetchImpl = async () => ({ok: success});
const renderButtons = () => {};
const refresh = () => { refreshed += 1; };
async function setScene(name) {"""
        + function
        + """
(async () => {
  assert.equal(await setScene('night'), true);
  assert.equal(sceneName, 'night');
  assert.deepEqual(events.at(-1), {scene:'night'});
  success = false;
  assert.equal(await setScene('plain'), false);
  assert.equal(sceneName, 'night');
  assert.deepEqual(backdrops.slice(-2), ['plain','night']);
  assert.deepEqual(events.at(-1), {scene:'night',failed:true});
  assert.equal(refreshed, 1);
  assert.equal(await setScene('unknown'), false);
})();
"""
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_home_scene_picker_tracks_canvas_and_disables_during_save():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    code = _JS.split("const quickScene = ", 1)[1].split("// A card in the wardrobe", 1)[
        0
    ]
    script = (
        """
const assert = require('node:assert/strict');
const listeners = {};
let complete;
const quickSceneNode = {value:'',disabled:true,events:{},
  replaceChildren(...options){this.options=options},
  addEventListener(name,fn){this.events[name]=fn}};
const statusNode = {textContent:''};
const stage = {classList:{toggle(){}}};
const Option = class { constructor(text,value){this.text=text;this.value=value} };
const document = {getElementById(id){
  return id==='quick-scene'?quickSceneNode:statusNode;
}};
const window = {KaiCanvas:{scenes:['room','night'],scene:'room',
  setScene(){return new Promise(resolve=>{complete=resolve})}},
  addEventListener(name,fn){listeners[name]=fn}};
const quickScene = """
        + code
        + """
(async()=>{
  listeners['kai-canvas-ready']();
  assert.equal(quickScene.disabled,false);
  assert.deepEqual(quickScene.options.map(o=>o.text),['Room','Night sky']);
  quickScene.value='night';
  const saving=quickScene.events.change();
  assert.equal(quickScene.disabled,true);
  listeners['kai-scene']({detail:{scene:'night',pending:true}});
  assert.match(sceneSwitchStatus.textContent,/Changing/);
  complete(true);
  await saving;
  assert.equal(quickScene.disabled,false);
  listeners['kai-scene']({detail:{scene:'room',failed:true}});
  assert.equal(quickScene.value,'room');
  assert.match(sceneSwitchStatus.textContent,/restored/);
  listeners['kai-scene']({detail:{scene:'cozy',pending:true}});
  assert.match(sceneSwitchStatus.textContent,/Loading cozy room/);
  listeners['kai-room-asset']({detail:{state:'fallback'}});
  assert.match(sceneSwitchStatus.textContent,/using Room/);
  listeners['kai-room-asset']({detail:{state:'ready'}});
  assert.match(sceneSwitchStatus.textContent,/Cozy room ready/);
  listeners['kai-canvas-unavailable']();
  assert.equal(quickScene.disabled,true);
  assert.match(sceneSwitchStatus.textContent,/unavailable/);
})().catch(e=>{console.error(e);process.exit(1)});
"""
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_full_body_camera_keeps_hair_and_feet_inside_landscape_and_portrait():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    source = (
        Path(__file__).parents[1] / "src/kai/backend/avatar/kai-avatar.js"
    ).read_text(encoding="utf-8")
    method = source.split("  _frameHead() {", 1)[1].split(
        "  /** Switch the camera:", 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
const THREE = {Vector3: class {constructor(){this.y=0}},
  MathUtils:{degToRad: d=>d*Math.PI/180}};
const CONFIG = {framing:'full',frameOffset:0};
const camera = {aspect:1,fov:28,position:{set(x,y,z){this.y=y;this.z=z}},
  updateProjectionMatrix(){},lookAt(){}};
const avatar = {vrm:{scene:{updateMatrixWorld(){}}},body:{offset:{y:0,z:0}},
  camera,cameraTarget:{set(){}},
  _bone(){return {getWorldPosition(v){v.y=1.25;return v}}},
  _frameHead(){"""
        + method
        + """};
for (const aspect of [2.6,2.3,0.85,1.15]) {
  camera.aspect=aspect;
  avatar._frameHead();
  const half=camera.position.z*Math.tan(camera.fov*Math.PI/360);
  assert.ok(camera.position.y+half >= 1.25*1.32, `hair clipped at ${aspect}`);
  assert.ok(camera.position.y-half <= -1.25*.06, `feet clipped at ${aspect}`);
  assert.ok(half*aspect >= .58, `gesture width clipped at ${aspect}`);
}
"""
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
