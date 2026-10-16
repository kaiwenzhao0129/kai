"""Check prop transitions against the real gesture scheduler without WebGL."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_held_props_are_released_before_free_hand_gestures():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    source = (
        Path(__file__).parents[1] / "src/kai/backend/avatar/gestures.js"
    ).read_text(encoding="utf-8")
    play = source.split("  function play(name, kind = null) {", 1)[1].split(
        "\n  function next() {", 1
    )[0]
    script = (
        "const assert = require('node:assert/strict');\n"
        "const DEFS = {wave:1,pickup:1,putdown:1,drink:1,feed:1,hug:1};\n"
        "const avatar = {vrm:null}; const capture=()=>{}; let started=[];\n"
        "const g={name:null,holding:null,prop:null,queue:[]};\n"
        "const start=(name,kind)=>started.push([name,kind]);\n"
        "const next=()=>{const step=g.queue.shift(); if(step) start(...step)};\n"
        "function play(name, kind=null) {" + play + "\n"
        "g.holding={userData:{kind:'cup'}};\n"
        "play('wave'); assert.equal(started[0][0],'putdown');\n"
        "assert.equal(g.queue[0][0],'wave');\n"
        "started=[]; play('pickup','book');\n"
        "assert.equal(started[0][0],'putdown');\n"
        "assert.deepEqual(g.queue[0],['pickup','book']);\n"
        "g.holding=null; g.name='pickup'; g.prop={userData:{kind:'cup'}};\n"
        "started=[]; play('wave'); assert.equal(started.length,0);\n"
        "assert.deepEqual(g.queue.map(x=>x[0]),['putdown','wave']);\n"
        "play('drink'); assert.deepEqual(g.queue.map(x=>x[0]),['drink']);\n"
        "g.prop.userData.kind='book'; play('drink');\n"
        "assert.deepEqual(g.queue.map(x=>x[0]),['putdown','pickup','drink']);\n"
        "g.name='putdown'; play('drink');\n"
        "assert.deepEqual(g.queue.map(x=>x[0]),['pickup','drink']);\n"
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
