import test from "node:test";
import assert from "node:assert/strict";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";

globalThis.document={hidden:false};
function setup(){
  const p=reactionPlayer(()=>0);
  const a={time:0,currentEmotion:"neutral",currentActivity:"idle"};
  const step=(time,auto=true,motion=true)=>{
    a.time=time;
    return {...p.sample(a,auto,motion,.1)};
  };
  const signal=(value,seen,epoch=seen)=>p.observe(value,seen,epoch,epoch/1000,a.time);
  step(0);
  signal("absent",100000);
  return {p,a,step,signal};
}

test("two distinct absences then a fresh presence lift and settle once",()=>{
  const {signal,step}=setup();
  signal("absent",160000);
  signal("present",220000);
  const v=step(.675);
  assert.ok(v.smile>.4 && v.y<0 && v.eyes===0);
  step(1.5);step(1.8);
  signal("present",280000);
  assert.ok(step(2.475).smile<.001);
});

test("duplicate, unknown, disabled, old and out-of-order signals cannot trigger",()=>{
  for(const observations of [
    [["absent",100000,160000]], [["absent",110000]],
    [["absent",160000],["unknown",170000]], [["absent",160000],[null]],
    [["absent",160000],["absent",120000]], [["absent",160000],["present",180000,280000]],
    [["absent",160000],["present",200000,150000]], [["absent",160000],["absent",NaN]]
  ]){
    const {signal,step}=setup();
    for(const args of observations)signal(...args);
    signal("present",220000);
    assert.equal(step(.675).smile,0);
  }
  const {signal,step}=setup();
  signal("absent",160000);signal("present",300000);
  assert.equal(step(.675).smile,0);
});

test("blocked arrivals do not queue and a tab greeting shares the cooldown",()=>{
  for(const key of ["auto","motion","quietMode","speaking","sad","gaze","busy"]){
    const {a,signal,step}=setup();
    signal("absent",160000);signal("present",220000);
    if(key==="busy")signal(null);
    if(key==="quietMode")a.quietMode=true;
    if(key==="speaking")a.currentActivity="speaking";
    if(key==="sad")a.currentEmotion="sad";
    if(key==="gaze")a.pointerGaze={until:1};
    assert.equal(step(.5,key!=="auto",key!=="motion").smile,0);
    Object.assign(a,{quietMode:false,currentActivity:"idle",currentEmotion:"neutral"});
    assert.equal(step(1.05).smile,0);
  }
  const {signal,p,step}=setup();
  signal("absent",160000);signal("present",220000);
  assert.ok(step(.675).smile>.4);
  p.visibility(true,222,1);p.visibility(false,232,1);
  assert.equal(step(1.675).smile,0);
});

test("a pat or manual cue wins over a simultaneous observation",()=>{
  for(const name of ["wink","pet"]){
    const {p,signal,step}=setup();
    signal("absent",160000);
    if(name==="pet")p.pat(0,1);else p.start(name,0);
    signal("present",220000);
    step(.675);
    assert.equal(p.name,name);
  }
});
