import test from "node:test";
import assert from "node:assert/strict";
import {handMotion,armPose,drawArm} from "../src/kai/backend/avatar/hand-motion.js";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";

globalThis.document={hidden:false};
const arm={x:267,y:736,wx:135,wy:957,length:251,base:{width:750},
  radius:86,pivot:48,palm:{height:501},back:{height:501}};
function rig(fps=60){
  const player=reactionPlayer(()=>.5),right=handMotion(),left=handMotion();
  const a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
  const dt=1/fps;
  player.sample(a,true,1,dt);
  return {a,start:name=>player.start(name,a.time),
    step(enabled=true,elapsed=dt){
      a.time+=elapsed;
      const cue=player.sample(a,true,enabled?1:0,elapsed);
      return [right(cue,elapsed,enabled),
        left({hand:cue.leftHand,waveArc:cue.leftArc,stack:cue.stack},elapsed,enabled)];
    }};
}
for(const fps of [15,30,60,120]){
  test("paired lead and release at "+fps+" fps",()=>{
    for(const name of ["welcome","heartfelt","adore"]){
      const r=rig(fps);r.start(name);
      const frames=Array.from({length:fps*4},()=>r.step());
      const held=i=>frames.map(p=>p[i]?.lift>.5);
      const lead=(held(1).indexOf(true)-held(0).indexOf(true))/fps;
      const release=(held(1).lastIndexOf(true)-held(0).lastIndexOf(true))/fps;
      assert(lead>=.05&&lead<.22);
      assert(name==="welcome"?release>0:release<0);
      assert.deepEqual(frames.at(-1),[null,null]);
      const [right,left]=frames[fps];
      if(name==="welcome"){
        assert(Math.abs(left.wrist-right.wrist)>.02);
      }else{
        const tip=(sign,g)=>{
          const p=armPose({...arm,sign},g,1000,.004);
          return p.ey+p.reach*Math.cos(p.angle)+150*Math.cos(p.hand);
        };
        const low=tip(1,right),high=tip(-1,left);
        assert(high>430&&low-high>25&&low<610);
      }
    }
  });
}
test("single waves keep the other hand still",()=>{
  for(const name of ["hello","leftWave"]){
    const r=rig();r.start(name);
    const frames=Array.from({length:200},()=>r.step());
    const idle=name==="hello"?1:0;
    assert(frames.every(p=>!p[idle]));
    assert(frames.some(p=>p[1-idle]?.lift>.99));
  }
});
test("portrait sweep keeps both sets of fingertips within the 3:4 portrait",()=>{
  for(const name of ["welcome","leftWave","hello"]){
    const r=rig(120);r.start(name);
    for(let i=0;i<400;i++)r.step().forEach((g,j)=>{
      if(!g)return;
      const p=armPose({...arm,sign:j?-1:1},g,1000,0);
      const wrist=p.ex-p.reach*Math.sin(p.angle);
      const tip=wrist-160*p.scale*Math.sin(p.hand);
      assert(tip>=40);
    });
  }
});
test("paired gestures respect quiet and rest, cheerful waves yield to mood",()=>{
  for(const name of ["welcome","heartfelt","leftWave"]){
    for(const props of [{quietMode:true},{restingTogether:true},{consolidationActive:true},
      ...(name==="heartfelt"?[]:[{currentEmotion:"angry"},{currentEmotion:"sad"}])]){
      const r=rig();Object.assign(r.a,props);r.start(name);
      for(let i=0;i<180;i++)assert.deepEqual(r.step(),[null,null]);
    }
  }
});
test("manual interruption limits both arms and reduced motion resets immediately",()=>{
  const r=rig();
  let previous=[0,0];
  for(const name of ["welcome","leftWave","heartfelt","hello","giggle"]){
    r.start(name);
    for(let i=0;i<65;i++){
      const current=r.step().map(p=>p?(p.wave?1:-1)*p.lift:0);
      current.forEach((x,j)=>assert(Math.abs(x-previous[j])<.08));
      previous=current;
    }
  }
  assert.deepEqual(r.step(false),[null,null]);
  assert.deepEqual(r.step(true,2),[null,null]);
});
test("palm pivots at the end of each forearm with opposite handedness",()=>{
  const r=rig();r.start("welcome");
  for(let i=0;i<140;i++)r.step().forEach((g,j)=>{
    if(!g)return;
    const moves=[],scales=[];
    const ctx={save(){},restore(){},rotate(){},beginPath(){},arc(){},lineTo(){},
      closePath(){},clip(){},transform(){},drawImage(){},
      translate(...args){moves.push(args)},scale(...args){scales.push(args)}};
    const limb={...arm,sign:j?-1:1};
    const p=armPose(limb,g,1000,.004);
    drawArm(ctx,limb,g,1000,.004,{headX:.005,headY:.006});
    assert.deepEqual(moves.at(-1),[0,p.reach]);
    assert.equal(scales[0][0]<0,!!j);
  });
});

test("explicit picker animates both arms while idle gestures stay muted",()=>{
  for(const props of [{quietMode:true},{restingTogether:true},{consolidationActive:true},
    {currentEmotion:"sad"},{currentEmotion:"angry"}]){
    const p=reactionPlayer(()=>.5);
    const a={time:0,currentActivity:"idle",currentEmotion:"neutral",...props};
    assert.ok(p.playPicker("welcome",0));
    let frame;
    for(let i=0;i<75;i++){
      a.time+=1/60;
      frame=p.sample(a,false,1,1/60);
    }
    assert.ok(frame.hand>.9&&frame.leftHand>.9);
    p.stop(a.time);
    assert.equal(p.requested,false);
    assert.equal(p.sample(a,false,1,1/60).hand,0);
  }
});
test("a chosen hand action survives a non-idle status but respects disabled motion",()=>{
  const p=reactionPlayer(()=>.5);
  const a={time:0,currentActivity:"thinking",currentEmotion:"neutral"};
  for(const name of ["tea","book","phone","stretch","hairTuck","sleepyRub"]){
    assert.ok(p.playPicker(name,a.time));
    a.time+=.05;
    p.sample(a,true,1,.05);
    assert.equal(p.name,name);
    const frame=p.sample(a,true,0,.05);
    assert.equal(p.name,null);
    assert.equal(frame.hand,0);
    assert.equal(frame.leftHand,0);
  }
});
