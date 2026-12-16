import test from "node:test";
import assert from "node:assert/strict";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";

globalThis.document={hidden:false};
function setup(){
  const p=reactionPlayer(()=>.5);
  const a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
  const at=(time,auto=true,motion=true)=>{
    const dt=time-a.time;
    a.time=time;
    return {...p.sample(a,auto,motion,dt)};
  };
  const away=(start,end)=>{
    p.visibility(true,start,a.time);
    p.visibility(false,end,a.time);
  };
  at(0);
  return {p,a,at,away};
}

test("pat release holds a quiet directional smile and settles at varied frame rates",()=>{
  for(const fps of [15,30,60,120]){
    const {p,at}=setup();
    p.pat(0,-.6);
    let last=1;
    for(let i=1;i<=fps*6;i++){
      const t=i/fps,v=at(t);
      if(t>1.1)assert.ok(v.smile<=last+1e-8);
      if(t===2){
        assert.equal(p.name,null);
        assert.ok(v.smile>.2 && v.blush>.08 && v.tilt<0 && v.heart<.0001);
      }
      last=v.smile;
    }
    assert.ok(last<1e-8);
  }
});

test("short switches ignored, long absence greets once and respects cooldown",()=>{
  const {at,away}=setup();
  away(0,7.99);assert.equal(at(.7).smile,0);
  away(8,16);assert.equal(at(.8).smile,0);
  const v=at(1.375);
  assert.ok(v.smile>.3 && v.eyes<0 && v.tilt>0);
  away(17,26);assert.equal(at(2).smile,0);
  away(27,36);assert.ok(at(2.675).smile>.3);
  away(37,60);assert.equal(at(999).smile,0);
});

test("speech, quiet, mood, reduced motion and opt-out cancel without resuming",()=>{
  for(const change of [{currentEmotion:" SAD "},{currentEmotion:"angry"},{currentEmotion:"concerned"},
    {currentActivity:"speaking"},{currentActivity:"listening"},{quietMode:true},
    {restingTogether:true},{consolidationActive:true},{motion:false},{auto:false}]){
    const {p,a,at,away}=setup();
    p.pat(0,1);assert.ok(at(1.8).smile>.15);
    const original={...a};
    Object.assign(a,change);
    assert.ok(at(1.9,change.auto,change.motion).smile<.02);
    assert.ok(at(2,change.auto,change.motion).smile<.002);
    away(0,10);
    assert.equal(at(2.5,change.auto,change.motion).smile,0);
    Object.assign(a,original,{time:2.5,quietMode:false,restingTogether:false,consolidationActive:false});
    assert.equal(at(2.8).smile,0);
  }
});

test("directed gaze and manual cues take priority over the greeting",()=>{
  const {p,a,at,away}=setup();
  away(0,10);a.pointerGaze={until:1};
  assert.equal(at(.6).smile,0);
  away(11,32);p.start("shake",.6);
  assert.equal(at(1.25).smile,0);
  assert.equal(p.name,"shake");
});
