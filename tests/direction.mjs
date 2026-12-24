import test from "node:test";
import assert from "node:assert/strict";
import {directionInput} from "../src/kai/backend/avatar/direction.js";
import {followThrough} from "../src/kai/backend/avatar/conversation-motion.js";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";

const avatar=()=>({time:0,currentActivity:"idle",currentEmotion:"neutral",
  gazeCurrent:{yaw:0,pitch:0},gazeBase:{yaw:0,pitch:.05}});
const target={x:.9,y:-.7};
test("mirror once, reject noise and invalid samples, expire the target",()=>{
  const d=directionInput();
  d.accept({state:"moving",...target},0);
  d.accept({state:"moving",x:.87,y:-.72},100);
  assert.deepEqual(d.value(110),{x:-.9,y:-.7});
  d.accept({state:"moving",x:NaN,y:0},200);
  d.accept({state:"moving",x:2,y:0},400);
  assert.equal(d.value(601),null);
  d.accept({state:"moving",...target},700,false);
  assert.deepEqual(d.value(700),target);
  d.reset();assert.equal(d.value(701),null);
});
for(const fps of [15,39,60,120])test("eye lead, head follow and loss at "+fps+" fps",()=>{
  const follow=followThrough(),a=avatar();
  const step=t=>follow(a,1/fps,0,0,0,1,false,t);
  let v;
  for(let i=0;i<Math.ceil(.07*fps);i++)v=step(target);
  assert.ok(v.yaw>.1&&v.pitch>0&&v.dx<.002);
  for(let i=0;i<fps;i++)v=step(target);
  assert.ok(v.dx>.003&&v.dy<0&&v.roll>0);
  for(let i=0;i<fps;i++){
    const before=v;
    v=step(null);
    assert.ok(v.yaw>=0&&v.yaw<before.yaw);
  }
  assert.ok(v.dx<.001&&v.yaw<.001);
  v=follow(a,2,0,0,0,0,false,target);
  for(const k of ["yaw","pitch","roll","dx","dy"])assert.equal(Math.abs(v[k]),0);
});
test("pointer, manual cues and directed gaze take priority",()=>{
  globalThis.document={hidden:false};
  const a=avatar(),p=reactionPlayer(()=>0);
  p.sample(a,true,1,.1);
  a.time=20;p.sample(a,true,1,.1,true);
  assert.equal(p.name,null);
  p.start("wink",20);p.sample(a,true,1,.1,true);
  assert.equal(p.name,"wink");
  const f=followThrough();
  assert.equal(f(a,.1,0,0,0,1,true,target).yaw,0);
  a.pointerGaze={until:23};a.gazeCurrent.yaw=-.12;
  assert.ok(f(a,.1,0,0,0,1,false,target).yaw<0);
  a.pointerGaze=null;a.gazeBase.yaw=-.12;
  assert.ok(f(a,.1,0,0,0,1,false,target).yaw<0);
});
