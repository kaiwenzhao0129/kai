"""Selected external Mixamo assets and pure clip-envelope behavior."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(r"C:\Users\kaiwe\Downloads\Kai Motion Clips 2026-10-29")


def test_selected_clip_manifest_and_external_assets():
    manifest = json.loads(
        (ROOT / "tools/motion-clips/manifest.json").read_text(encoding="utf-8")
    )
    assert set(manifest["clips"]) == {"idle", "walk", "sit"}
    assert manifest["source"] == "Adobe Mixamo"
    assert manifest["license_url"].startswith("https://helpx.adobe.com/")
    assert not (ROOT / "src/kai/backend/avatar/clips").exists()
    if not SOURCE.is_dir():
        pytest.skip("owner-provided FBX files are external to the checkout")
    assert (SOURCE / "SOURCE-NOTES.txt").is_file()
    for entry in manifest["clips"].values():
        file = SOURCE / entry["file"]
        assert file.is_file()
        assert hashlib.sha256(file.read_bytes()).hexdigest().upper() == entry["sha256"]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_clip_paths_fades_missing_fallback_and_hand_ownership():
    script = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync('src/kai/backend/avatar/clip-motion.js','utf8');
const {validClipFile, createClipMotion, handClipWeight}=await import(
  'data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
for(const name of ['01_Breathing_Idle.fbx','walk.vrma']) assert(validClipFile(name));
for(const name of ['../walk.fbx','sub/walk.fbx','walk.txt','..walk.fbx',''])
  assert(!validClipFile(name),`rejected ${name}`);
const blend=createClipMotion();
let frame=blend.update(.1,{available:[]});
assert.deepEqual(frame.weights,{idle:0,walk:0,sit:0},
  'missing files use procedural base');
frame=blend.update(.1,{available:['idle','walk','sit']});
assert(frame.weights.idle>0 && frame.weights.idle<.7,'idle eases in');
assert(frame.armWeights.idle>0 && frame.armWeights.idle<frame.weights.idle,
  'idle arms ease in after torso');
frame=blend.update(.05,{available:['idle','walk','sit'],handsBusy:true});
assert.equal(frame.armWeights.idle,0,'a held prop immediately owns the arms');
frame=blend.update(.05,{available:['idle','walk','sit']});
assert(frame.armWeights.idle>0 && frame.armWeights.idle<frame.weights.idle,
  'idle arms ease back after the prop is released');
frame=blend.update(.05,{available:['idle','walk','sit'],walk:1});
assert(frame.weights.walk>0 && frame.weights.walk<1,'walk eases in');
assert(frame.weights.idle>0 && frame.weights.idle<.7,'idle eases out');
for(let n=0;n<15;n++) frame=blend.update(.05,{available:['idle','walk','sit'],sit:1});
assert.equal(frame.weights.walk,0);
assert.equal(frame.weights.sit,1,'settled sitting uses the seated clip');
assert(frame.armWeights.sit>0,'free seated arms ease into the clip');
assert.equal(handClipWeight(frame.weights.sit,'pickup'),0);
assert.equal(handClipWeight(frame.weights.sit,'cup'),0);
assert.equal(handClipWeight(frame.weights.sit,null),1);
frame=blend.update(.05,{available:['idle','walk','sit'],sit:.5});
assert(frame.weights.sit<1 && frame.weights.sit>0,'stand crossfades to procedural');
frame=blend.update(.05,{available:['idle','walk','sit'],reduced:true});
assert.deepEqual(frame.weights,{idle:0,walk:0,sit:0},'reduced motion stops clips');
assert.deepEqual(frame.armWeights,{idle:0,sit:0},'reduced motion stops arm clips');
blend.reset();
assert.deepEqual(blend.update(0,{available:[]}).times,{idle:0,walk:0,sit:0});
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
