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
motion.setState('idle', 'neutral');
pose = motion.update(0.05, {resting:true});
assert(pose.resting > 0 && Math.abs(pose.balance) < 0.01);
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
