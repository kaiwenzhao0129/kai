"""The small ambient layer yields to actions and does not loop a reaction."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_ambient_motion_targets_and_action_suppression() -> None:
    script = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source = readFileSync('src/kai/backend/avatar/ambient-motion.js', 'utf8');
const {createAmbientMotion} = await import('data:text/javascript;base64,' +
  Buffer.from(source).toString('base64'));
const motion = createAmbientMotion(() => 0.9);
let pose;
for (let i = 0; i < 340; i++) pose = motion.update(0.05);
assert(pose.balance > 0.1, 'idle should settle into a modest held shift');
for (let i = 0; i < 180; i++) pose = motion.update(0.05, {occupied:true});
assert(Math.abs(pose.balance) < 0.01, 'explicit action owns the body');
motion.setState('listening', 'neutral');
for (let i = 0; i < 200; i++) pose = motion.update(0.05);
assert(Math.abs(pose.balance) < 0.01, 'listening is attentive and still');
motion.setState('thinking', 'neutral');
motion.setState('speaking', 'happy');
let peak = 0;
for (let i = 0; i < 30; i++) {
  pose = motion.update(0.05);
  peak = Math.max(peak, pose.nod);
}
assert(peak > 0 && peak <= 0.022, 'speaking has one restrained acknowledgement');
for (let i = 0; i < 200; i++) pose = motion.update(0.05);
assert.equal(pose.nod, 0, 'the acknowledgement must not repeat');
motion.setState('listening', 'neutral');
motion.setState('speaking', 'neutral');
pose = motion.update(0.05, {quiet:true});
assert.equal(pose.nod, 0, 'quiet mode suppresses reaction');
pose = motion.update(0.05, {reduced:true});
assert.equal(pose.balance, 0, 'reduced motion suppresses balance shift');
const thinking = createAmbientMotion(() => 0.9);
thinking.setState('thinking', 'neutral');
for (let i = 0; i < 360; i++) pose = thinking.update(0.05);
assert(pose.balance > 0.01 && pose.balance <= 0.38,
  'a sustained thinking pause gets a restrained posture shift');
for (let i = 0; i < 100; i++) pose = thinking.update(0.05, {quiet:true});
assert(Math.abs(pose.balance) < 0.01,
  'quiet mode eases thinking posture back to centre');
pose = thinking.update(0.05, {reduced:true});
assert.equal(pose.balance, 0, 'reduced motion suppresses thinking posture');
const handoff = createAmbientMotion(() => 0.9);
handoff.setState('thinking', 'neutral');
for (let i = 0; i < 360; i++) pose = handoff.update(0.05);
const thinkingBalance = pose.balance;
handoff.setState('idle', 'neutral');
pose = handoff.update(0.05);
assert(pose.balance < thinkingBalance && pose.balance > thinkingBalance * 0.9,
  'thinking-to-idle eases amplitude instead of jumping');
const reverse = createAmbientMotion(() => 0.9);
for (let i = 0; i < 360; i++) pose = reverse.update(0.05);
const idleBalance = pose.balance;
reverse.setState('thinking', 'neutral');
pose = reverse.update(0.05);
assert(pose.balance < idleBalance && pose.balance > idleBalance * 0.9,
  'idle-to-thinking eases the current posture instead of snapping');
motion.setState('idle', 'neutral');
pose = motion.update(0.05, {resting:true});
assert(pose.resting > 0 && Math.abs(pose.balance) < 0.01);
const fidget = createAmbientMotion(() => 0);
for (let i = 0; i < 406; i++) pose = fidget.update(0.05);
assert(pose.hand.left > 0.5, 'idle occasionally loosens one hand');
pose = fidget.update(0.05, {reduced:true});
assert.equal(pose.hand.left, 0, 'reduced motion stops hand variation immediately');
for (let i = 0; i < 100; i++) pose = fidget.update(0.05, {occupied:true});
assert(pose.hand.left < 0.01 && pose.hand.right === 0,
  'an action smoothly takes ownership of the hands');
for (let i = 0; i < 200; i++) pose = fidget.update(0.05, {quiet:true});
assert(pose.hand.left < 0.001 && pose.hand.right === 0,
  'quiet mode suppresses spontaneous hand motion');
pose = fidget.update(0.05, {reduced:true});
assert(pose.hand.left < 0.001 && pose.hand.right === 0,
  'reduced motion suppresses spontaneous hand motion');
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_avatar_wires_existing_activity_and_quiet_controls() -> None:
    avatar = (ROOT / "src/kai/backend/avatar/kai-avatar.js").read_text(encoding="utf-8")
    home = (ROOT / "src/kai/backend/home_page.py").read_text(encoding="utf-8")
    assert (
        "this.ambientMotion.setState(this.currentActivity, this.currentEmotion)"
        in avatar
    )
    assert "body?.gesture || body?.holding" in avatar
    assert 'window.addEventListener("kai-quiet-mode"' in avatar
    assert 'window.addEventListener("kai-rest-mode"' in avatar
    assert 'window.dispatchEvent(new CustomEvent("kai-quiet-mode"' in home
    assert 'window.dispatchEvent(new CustomEvent("kai-rest-mode"' in home


def test_idle_hand_adjustments_use_the_existing_gesture_owner() -> None:
    body = (ROOT / "src/kai/backend/avatar/body.js").read_text(encoding="utf-8")
    gestures = (ROOT / "src/kai/backend/avatar/gestures.js").read_text(encoding="utf-8")
    assert "hands.update(dt, s.walk > 0.05, avatar.ambientPose.hand)" in body
    assert "ambientHand?.[side]" in gestures
    assert "!walking && !g.def && !g.holding" in gestures


def test_interrupt_keeps_held_prop_until_explicit_release() -> None:
    gestures = (ROOT / "src/kai/backend/avatar/gestures.js").read_text(encoding="utf-8")
    cancel = gestures.split("  function cancel() {", 1)[1].split("\n  }", 1)[0]
    assert "g.queue = []" in cancel
    assert "if (g.holding)" in cancel
    assert "else dropProp(true)" in cancel
    assert "g.tableWanted = 0" in cancel
