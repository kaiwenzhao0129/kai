import test from "node:test";
import assert from "node:assert/strict";
import {posture,postureBands} from "../src/kai/backend/avatar/posture.js";
import {outfit} from "../src/kai/backend/avatar/portrait-parts.js";

const listen={motion:1,listen:1};
const still=posture()(listen,0);
const near=(a,b)=>assert(Math.abs(a-b)<1e-9,`${a} vs ${b}`);
function sample(fps,cue=listen){
  const step=posture();
  let pose;
  for(let i=0;i<fps;i++)pose=step(cue,1/fps);
  return pose;
}
test("head leads, shoulders catch up without overshoot",()=>{
  const step=posture();
  let p=still;
  for(let i=1;i<=120;i++){
    const next=step(listen,1/60);
    assert(next.headX>=p.headX&&next.shoulderX>=p.shoulderX);
    assert(next.headX<=.004&&next.shoulderX<=.004*.38);
    if(i===12)assert(next.headX>.004*.7&&next.shoulderX<.004*.38*.3);
    p=next;
  }
});
test("held thinking posture is symmetric at different frame rates",()=>{
  const reference=sample(120,{motion:1,think:1});
  for(const fps of [15,30,39,60,120]){
    const p=sample(fps,{motion:1,think:-1});
    near(p.headX,-reference.headX);near(p.headY,reference.headY);
    near(p.shoulderX,-reference.shoulderX);near(p.shoulderY,reference.shoulderY);
  }
});
test("mouth activity alone cannot drive posture",()=>{
  const step=posture();
  for(let i=0;i<180;i++)assert.deepEqual(step({motion:1,aa:Math.sin(i*8*Math.PI/60)},1/60),still);
  assert(step({motion:1,beat:1},1/60).headY>0);
});
test("pauses and motion off clear both stages",()=>{
  const step=posture();
  for(const dt of [-1,NaN,Infinity,.251,.02]){
    step(listen,.1);
    assert.deepEqual(step(dt===.02?{motion:0}:listen,dt),still);
    assert.deepEqual(step({motion:1},.1),still);
  }
});
test("no waist displacement or collapsed bands under extreme inputs",()=>{
  const step=posture();
  for(let i=0;i<600;i++){
    const sign=Math.floor(i/24)%2?1:-1;
    const p=step({motion:2,side:sign,dip:-sign},1/30);
    assert(Math.abs(p.headX)<=.015&&Math.abs(p.headY)<=.009);
    for(const h of [480,960,1280]){
      const edges=postureBands(h,Math.round(.46*h),sign*.007,p);
      for(let j=1;j<edges.length;j++){
        const [r,,y]=edges[j-1],[s,,v]=edges[j];
        assert(s+v-r-y>.5*(s-r));
      }
      near(edges[3][1]+h*p.headX,0);near(edges[3][2]+h*p.headY,0);
    }
  }
});
test("rendered bands join exactly and tie moves with the collar",()=>{
  const bands=[];
  const ctx={save(){},restore(){},translate(x,y){bands.push({x,y})},
    transform(a,b,c,d){Object.assign(bands.at(-1),{c,d})},
    drawImage(tile,x,y){if(bands.length)bands.at(-1).row=y}};
  const p=sample(30,{motion:1,think:-1});
  outfit(ctx,{base:{width:900,height:1140},tie:{tile:{},t:460,l:390}},{chest:.004,tie:.025},1000,p);
  assert.equal(bands.length,5);
  for(let i=0;i<3;i++){
    const a=bands[i],b=bands[i+1],dy=b.row-a.row;
    near(a.x+dy*a.c,b.x);near(a.y+dy*a.d,b.y);
  }
  near(bands[4].x-390,bands[1].x);near(bands[4].y,bands[1].y);
  near(bands[4].d,bands[1].d);
});
