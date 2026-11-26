import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_motion_timing_and_loop_boundary():
    script = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const m=await import('data:text/javascript;base64,'+Buffer.from(
  readFileSync('src/kai/backend/avatar/clip-motion.js')).toString('base64'));
const simulate=hz=>{const c=m.createClipMotion();let f;
  for(let i=0;i<hz/2;i++)f=c.update(1/hz,{available:['idle']});
  return f.weights.idle;};
assert(Math.abs(simulate(30)-simulate(120))<.001);
assert(m.loopSample(1.99999,2).seam>.999);
assert.equal(m.loopSample(2,2).time,0);
assert.deepEqual(m.loopSample(1,0),{time:0,seam:0});
const c=m.createClipMotion();
assert(Number.isFinite(c.update(Infinity,{available:['idle']}).weights.idle));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
