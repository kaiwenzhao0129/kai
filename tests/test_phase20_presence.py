"""Clock/freshness and interrupted pose behavior without hardware or personal assets."""

import shutil
import subprocess
from pathlib import Path

import pytest

AVATAR = Path(__file__).parents[1] / "src/kai/backend/avatar"


def run_js(source):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    result = subprocess.run(
        [node, "--input-type=module", "-"],
        input=source,
        encoding="utf-8",
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


def test_room_clock_crosses_days_in_its_configured_zone_and_tracks_stale_signals():
    source = (AVATAR / "room-info.js").read_text(encoding="utf-8")
    run_js(
        source
        + """
import assert from 'node:assert/strict';
const now = new Date('2026-10-14T02:30:00Z');
const la = roomClock(now, 'America/Los_Angeles', 'en-GB');
assert.equal(la.time, '19:30');
assert.match(la.date, /13/);
assert.match(roomClock(now, 'UTC', 'en-GB').date, /14/);
assert.equal(roomClock(now, 'invalid/zone'), null);
assert.equal(roomClock(new Date('invalid'), 'UTC'), null);
for (const at of ['2026-11-01T08:30:00Z', '2026-11-01T09:30:00Z']) {
  const repeated = roomClock(new Date(at), 'America/Los_Angeles', 'en-GB');
  assert.match(repeated.time, /^0?1:30$/);
}
assert.equal(signalView(null, 0).state, 'unknown');
assert.equal(signalView({connected:true, at:0}, 5000).state, 'current');
assert.equal(signalView({connected:true, at:0}, 30001).state, 'stale');
assert.equal(signalView({connected:true, at:5000}, 0).state, 'stale');
assert.equal(signalView({connected:false, at:0}, 50000).state, 'unavailable');
"""
    )


def test_room_preferences_persist_and_invalid_zone_does_not_replace_working_clock():
    source = (AVATAR / "room-info.js").read_text(encoding="utf-8")
    run_js(
        source
        + """
import assert from 'node:assert/strict';
const stored = new Map([['kai.room-timezone', 'UTC']]);
globalThis.localStorage = {getItem:k=>stored.get(k)??null,
  setItem:(k,v)=>stored.set(k,v)};
const nodes = new Map(), events = {};
globalThis.document = { getElementById(id) {
  if (!nodes.has(id)) nodes.set(id, {dataset:{}, events:{}, attrs:{},
    addEventListener(k,f){this.events[k]=f}, setAttribute(k,v){this.attrs[k]=v}});
  return nodes.get(id);
}, addEventListener(k,f){events[k]=f} };
globalThis.window = {addEventListener(k,f){events[k]=f}};
globalThis.setInterval = ()=>0;
mountRoomInfo();
assert.equal(nodes.get('room-clock').hidden, false);
assert.equal(nodes.get('room-connection').hidden, false);
const zone = nodes.get('room-timezone');
zone.value='invalid/zone'; zone.events.change();
assert.equal(zone.attrs['aria-invalid'], 'true');
assert.equal(stored.get('kai.room-timezone'), 'UTC');
zone.value='America/Los_Angeles'; zone.events.change();
assert.equal(stored.get('kai.room-timezone'), 'America/Los_Angeles');
const check = nodes.get('room-clock-enabled');
check.checked=false; check.events.change();
assert.equal(nodes.get('room-clock').hidden, true);
assert.equal(stored.get('kai.room-clock'), 'off');
events['kai-room-signal']({detail:{connected:false}});
assert.equal(nodes.get('room-connection').dataset.state, 'unavailable');
assert.equal(nodes.get('room-connection').textContent, 'Connection unavailable');
mountRoomInfo();
assert.equal(nodes.get('room-clock-enabled').checked, false);
"""
    )


def test_gesture_replacement_and_cancellation_preserve_the_rendered_pose():
    source = (AVATAR / "gestures.js").read_text(encoding="utf-8")
    source = source.replace(
        'import * as THREE from "three";',
        "const THREE = {Vector3:class {}, Quaternion:class {}};",
    )
    run_js(
        source
        + """
import assert from 'node:assert/strict';
const bones = new Map();
const avatar = {vrm:{scene:{}}, _bone(name) {
  if (!bones.has(name)) bones.set(name, {userData:{},rotation:{x:0,y:0,z:0,
    set(x,y,z){Object.assign(this,{x,y,z})}}});
  return bones.get(name);
}};
const hands = createGestures({avatar, flip:()=>-1});
const snapshot = () => [...bones.values()].map(b=>
  [b.rotation.x,b.rotation.y,b.rotation.z]);
function frame(dt) {
  for(const b of bones.values()) b.rotation.set(0,0,0);
  hands.update(dt,false);
}
hands.play('wave');
for(let i=0;i<60;i++) frame(1/60);
const wave = snapshot();
hands.play('hug'); frame(0);
assert.deepEqual(snapshot(), wave); // no one-frame reset on replacement
for(let i=0;i<24;i++) frame(1/60);
const hug = snapshot();
assert.notDeepEqual(hug,wave);
hands.cancel(); frame(0);
assert.deepEqual(snapshot(), hug); // cancellation begins at the displayed pose
for(let i=0;i<40;i++) frame(1/60);
assert(snapshot().flat().every(x=>Math.abs(x)<1e-8));
assert.equal(hands.playing,null);
const clipArm = bones.get('rightLowerArm');
clipArm.rotation.set(0.1,0.2,0.3);
hands.update(1/60,false);
assert.deepEqual([clipArm.rotation.x,clipArm.rotation.y,clipArm.rotation.z],[0.1,0.2,0.3]);
assert.equal(hands.play('missing-clip'),false);
hands.play('wave'); frame(1/60);
assert.equal(hands.playing,'wave'); // recovery allows the next gesture
"""
    )
