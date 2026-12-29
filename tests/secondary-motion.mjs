import test from "node:test";
import assert from "node:assert/strict";
import {secondaryMotion,hairOffsets} from "../src/kai/backend/avatar/secondary-motion.js";
import {trimLayers,tails,outfit,ear} from "../src/kai/backend/avatar/portrait-parts.js";

const neutral={motion:1};
const turn={motion:1,roll:.11,yaw:.13,x:-.04,y:.025,perk:.8,breath:.8,laugh:.4};
const zero=secondaryMotion()(neutral,0);
function simulate(fps,input=turn){
  const solve=secondaryMotion();
  solve(neutral,1/60);
  let pose;
  for(let i=0;i<fps;i++)pose=solve(input,1/fps);
  return pose;
}
test("turn and settle agree across 15, 30, 39, 60 and 120 fps",()=>{
  const reference=simulate(120);
  for(const fps of [15,30,39,60])assert.deepEqual(simulate(fps),reference);
  assert(reference.tip>reference.mid&&reference.tie>0);
  assert(reference.earL>0&&reference.earR<0);
});
test("breath lifts the collar and gently separates the tails",()=>{
  const pose=simulate(60,{motion:1,breath:1});
  assert(pose.chest>.003&&pose.chest<.005);
  assert(hairOffsets(pose,1)[4]>0);
  assert.equal(hairOffsets(pose,1)[4],-hairOffsets(pose,-1)[4]);
  assert(pose.earL>0&&pose.earR<0);
});
test("motion off, invalid time and pauses discard stored impulses",()=>{
  for(const dt of [.3,NaN,-1,Infinity,1/30]){
    const solve=secondaryMotion();
    const moving=solve(turn,.1);
    assert.deepEqual(solve(neutral,0),moving);
    assert.deepEqual(solve({...turn,motion:dt===1/30?0:1},dt),zero);
    assert.deepEqual(solve(neutral,.1),zero);
  }
});
test("abrupt direction reversals remain bounded and settle",()=>{
  const solve=secondaryMotion();
  const cap={earL:.12,earR:.12,mid:.062,tip:.115,spread:.042,tie:.105,chest:.007};
  for(let i=0;i<600;i++){
    const s=i%2?1:-1;
    const pose=solve({...turn,roll:s,x:-s,y:s,yaw:NaN,perk:s,motion:5},1/(15+i%91));
    for(const k in cap)assert(Math.abs(pose[k])<=cap[k]);
  }
  for(let i=0;i<40;i++)solve(neutral,.1);
  assert(Object.values(solve(neutral,.1)).every(v=>Math.abs(v)<1e-7));
});
test("both roots stay pinned and consecutive bends join",()=>{
  const sections=[];
  const ctx={save(){},restore(){},translate(x,y){sections.push({x,y})},
    transform(a,b,c){sections.at(-1).shear=c},drawImage(){}};
  tails(ctx,{tile:{width:501,height:723},l:20,t:83,span:1.3},simulate(30));
  assert.equal(sections.length,8);
  for(const i of [0,4]){
    assert.equal(sections[i].shear,0);
    assert.equal(sections[i].x,i?345:20);
    for(let j=i;j<i+3;j++){
      const a=sections[j],b=sections[j+1];
      assert(Math.abs(b.x-a.x-a.shear*(b.y-a.y))<1e-8);
    }
  }
});
test("ear pivots stay inside and the knot follows the collar",()=>{
  const moves=[],draws=[];
  const ctx={save(){},restore(){},rotate(){},transform(){},
    translate(...args){moves.push(args)},drawImage(...args){draws.push(args)}};
  const part={tile:{width:80,height:100},l:400,t:410};
  ear(ctx,part,.1);
  assert.deepEqual(moves[0],[440,494]);
  outfit(ctx,{base:{width:960,height:1140},tie:part},simulate(60),1000);
  assert.equal(moves[1][1],draws[3][6]);
  assert(moves[1][1]<410);
  assert.equal(draws[4][6],680);
});
test("unknown outfits leave visible meshes alone",()=>{
  const meshes=[{name:"Manuka_kemono_ear",visible:true}];
  assert.equal(trimLayers(meshes,()=>assert.fail()),null);
  assert(meshes[0].visible);
});
