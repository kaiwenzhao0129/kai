import test from "node:test";
import assert from "node:assert/strict";
import {fit,stablePoint} from "../src/kai/backend/avatar/calibration.js";
import {directionInput} from "../src/kai/backend/avatar/direction.js";

const points=[{x:.13,y:-.05},{x:-.32,y:-.04},{x:.82,y:-.02},{x:.15,y:-.44},{x:.12,y:.62}];
test("off-center camera rotations and reflections produce correct directions",()=>{
  for(const swap of [true,false])for(const sx of [1,-1])for(const sy of [1,-1]){
    const raw=points.map(({x,y})=>swap?{x:y*sx,y:x*sy}:{x:x*sx,y:y*sy});
    const [c,l,r,u,d]=raw.map(fit(raw));
    assert.ok(Math.hypot(c.x,c.y)<1e-8);
    assert.ok(l.x<-.77&&r.x>.77&&u.y<-.77&&d.y>.77);
    assert.ok(Math.abs(fit(raw)({x:1,y:1}).x)<=1);
  }
});
test("bad readings cannot replace a profile",()=>{
  const [c,l,r,u,d]=points;
  for(const bad of [null,[],[c,c,r,u,d],[c,l,r,l,r],[c,l,r,u,{x:NaN,y:.5}],
    [c,l,{x:.8,y:.9},u,d],[c,l,r,u,{x:.1,y:0}]])assert.equal(fit(bad),null);
  assert.equal(stablePoint([c,c,c,l,r,u,d]),null);
  assert.deepEqual(stablePoint([c,c,c,c,c,c,l]),c);
});

test("parallel but off-axis samples cannot fool the direction check",()=>{
  const [c,l,r,u,d]=points;
  assert.equal(fit([c,{...l,y:.42},{...r,y:.42},u,d]),null);
  assert.ok(fit(points));
});

test("cancel clears the latched gaze and ignores a delayed draft response",async t=>{
  let resolve;
  t.mock.method(globalThis,"fetch",()=>new Promise(r=>{resolve=r;}));
  const input=directionInput(),now=performance.now();
  let applied=0;
  input.accept({state:"moving",x:.9,y:0},now);
  input.tick(true,now,{calibration:{apply(){applied++;}}});
  input.reset();
  resolve({ok:true,json:()=>({state:"moving",x:.95,y:0})});
  await new Promise(r=>setImmediate(r));
  assert.equal(input.value(now+50),null);
  assert.equal(applied,0);
});
