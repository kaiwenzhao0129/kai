// Run with node --test tests/portrait-motion.mjs (Node 22.7+).
import test from "node:test";
import assert from "node:assert/strict";
import {conversationMotion, followThrough} from "../src/kai/backend/avatar/conversation-motion.js";

for (const fps of [15,39,60,120]) {
  const dt=1/fps;
  test("Gaze leads a limited follow at "+fps+" fps",()=>{
    const a={currentActivity:"idle",time:0,gazeBase:{yaw:0,pitch:0},
      gazeCurrent:{yaw:.45,pitch:.26},pointerGaze:{until:2}};
    const step=followThrough();
    let s=step(a,dt,0,0,0,1);
    assert(s.yaw/.45>s.dx/.008);
    assert(s.dx<.008*.2);
    for(let i=1;i<fps;i++)s=step(a,dt,0,0,0,1);
    assert(s.dx>.0075&&s.dx<=.008&&s.dy<0&&s.roll<=.021);
    for(let i=0;i<fps;i++)s=step(a,dt,0,0,0,1,true);
    assert(s.dx<.0003);
    assert.equal(step(a,2,0,0,0,1).dx,0);
    assert.equal(step(a,dt,0,0,0,0).roll,0);
    a.quietMode=true;
    assert(step(a,dt,0,0,0,1).dy===0);
  });
  test("Inhale, slow exhale, pause and interrupted rest at "+fps+" fps",()=>{
    const move=conversationMotion(()=>.5),a={currentActivity:"idle",visemeCurrent:{}};
    const rows=Array.from({length:Math.floor(4.7*fps)},()=>move(a,dt));
    const at=t=>rows[Math.round(t*fps)-1];
    assert(at(1.5).breath>.99&&at(3).breath>.25);
    assert.equal(at(4.3).breath,0);
    assert(at(4.3).shift>.5);
    assert(rows.every(s=>Math.abs(s.shift)<=1&&s.breath>=0&&s.breath<=1));
    a.currentActivity="listening";
    let s;
    for(let i=0;i<fps;i++)s=move(a,dt);
    assert(s.shift<.005);
    assert.deepEqual(move(a,NaN),s);
  });
}
