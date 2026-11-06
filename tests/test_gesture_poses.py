"""Exercise real gesture curves without loading WebGL or a personal avatar."""

import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node")


def test_cup_returns_to_its_grip_and_feeding_finishes():
    source = (
        Path(__file__).parents[1] / "src/kai/backend/avatar/gestures.js"
    ).read_text(encoding="utf-8")
    poses = source.split("// -- the things she picks up", 1)[0]
    poses = poses.replace('import * as THREE from "three";', "").replace("export ", "")
    script = (
        poses
        + r"""
const assert = require('node:assert/strict');
const held = holding({}, 'cup');
for (const t of [0, DEFS.drink.seconds]) {
  const p = {};
  DEFS.drink.at(t, p, {});
  assert.deepEqual(p, held);
}
const sip = {};
DEFS.drink.at(1.5, sip, {});
assert.notDeepEqual(sip.rightLowerArm, held.rightLowerArm);
for (const key of Object.keys(held).filter(k => /Proximal|Distal/.test(k))) {
  assert.deepEqual(sip[key], held[key]); // no regripping at her mouth
}
for (const [name, def] of Object.entries(DEFS)) {
  for (let t = 0; t <= def.seconds; t += 0.05) {
    const p = {};
    def.at(t, p, {});
    assert(Object.values(p).flat().every(Number.isFinite), name);
  }
}
const before = {}, after = {};
DEFS.feed.at(1.0, {}, before);
DEFS.feed.at(2.3, {}, after);
assert.equal(before.consumeAt, undefined);
assert.equal(after.consumeAt, 2.2);
const open = {}, hug = {};
DEFS.hug.at(0.45, open, {});
DEFS.hug.at(1.2, hug, {});
assert(hug.leftUpperArm && hug.rightUpperArm);
assert(hug.rightUpperArm[1] > open.rightUpperArm[1], 'arms reach forward');
assert(hug.rightLowerArm[1] < 1, 'wrists stay apart instead of clasping');
assert(hug.rightHand[0] < -1, 'palms open toward the user');
assert.equal(hug.leftUpperArm[1], -hug.rightUpperArm[1]);
"""
    )
    result = subprocess.run(
        [NODE, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
