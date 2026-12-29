import test from "node:test";
import assert from "node:assert/strict";
import {conversationGestures} from "../src/kai/backend/avatar/conversation-gestures.js";
import {armPose,handMotion} from "../src/kai/backend/avatar/hand-motion.js";

function rig(fps=60){
  const actor=conversationGestures();
  return (activity,emotion,seconds,enabled=true)=>Array.from({length:Math.round(seconds*fps)},
    ()=>actor.step(activity,emotion,1/fps,enabled));
}
for(const fps of [15,30,60,120]){
  test("one restrained gesture per sustained activity at "+fps+" fps",()=>{
    for(const [activity,mood,type] of [["thinking","neutral","ponder"],["speaking","excited","offer"],
      ["listening","concerned","care"],["speaking","sad","care"]]){
      const run=rig(fps),frames=run(activity,mood,16);
      assert.equal(frames.filter((p,i)=>p&&!frames[i-1]).length,1);
      assert.equal(frames.find(Boolean).name,type);
      assert(frames.slice(5*fps).every(p=>!p));
      if(type==="offer"){
        const stagger=(frames.findIndex(p=>p?.leftHand>.5)-frames.findIndex(p=>p?.hand>.5))/fps;
        assert(stagger>=.05&&stagger<.15);
      }
    }
  });
  test("hands clear mouth and eyes throughout the pose at "+fps+" fps",()=>{
    for(const [activity,mood] of [["thinking","neutral"],["speaking","excited"],["listening","sad"]]){
      const right=handMotion(),left=handMotion();
      let hits=0;
      for(const a of rig(fps)(activity,mood,5)){
        const r=right(a??{},1/fps,true);
        const l=left({hand:a?.leftHand,offer:a?.leftOffer,care:a?.care},1/fps,true);
        [r,l].forEach((g,index)=>{
          if(!g)return;
          const arm={x:267,y:736,wx:135,wy:957,length:251,base:{width:750},sign:index?-1:1};
          const p=armPose(arm,g,1000,.004);
          const x=p.ex-p.reach*Math.sin(p.angle)-155*p.scale*Math.sin(p.hand);
          const y=p.ey+p.reach*Math.cos(p.angle)+155*p.scale*Math.cos(p.hand);
          assert(Number.isFinite(x+y)&&x>15);
          assert(y>415||x<320,`${activity} x=${x} y=${y}`);
          if(g.lift>.96)hits++;
        });
      }
      assert(hits>0);
    }
  });
}
test("manual overrides consume time without replaying the suspended gesture",()=>{
  const run=rig();
  assert(run("speaking","excited",.72).some(p=>p?.offer>.9));
  assert(run("speaking","excited",2.55,false).every(p=>!p));
  assert(run("speaking","excited",.15).every(p=>!p));
  assert(run("listening","concerned",1.4).some(p=>p?.care>.9));
});
test("quick turns, transient emotions and contradictory moods stay quiet",()=>{
  const run=rig();
  for(const [activity,mood,t] of [["thinking","neutral",.25],["speaking","excited",.12],
    ["listening","sad",.2],["speaking","concerned",.2],["speaking","angry",1],
    ["thinking","annoyed",1],["idle","happy",10]])
    assert(run(activity,mood,t).every(p=>!p));
});
test("a happy reply uses one palm and short pauses cannot retrigger it",()=>{
  const run=rig();
  const first=run("speaking","happy",2);
  assert(first.some(p=>p?.hand>.95)&&first.every(p=>!p?.leftHand));
  run("idle","neutral",.4);
  assert(run("speaking","excited",12).every(p=>!p));
  run("idle","neutral",.4);
  assert(run("speaking","excited",1).some(p=>p?.leftHand>.9));
});
test("small fidget follows a relaxed reply only when it ends calmly",()=>{
  for(const [duration,mood,expected] of [[.7,"neutral",false],[2,"angry",false],[2,"relaxed",true]]){
    const run=rig();
    run("speaking","relaxed",duration);
    const frames=run("idle",mood,4);
    assert.equal(frames.some(p=>p?.name==="settle"&&p.fidget>.9),expected);
    assert(!frames.at(-1));
  }
});
test("interruption and stale frames consume the turn without replaying it",()=>{
  for(const dt of [.016,2,NaN,-1]){
    const actor=conversationGestures(),step=(time,enabled=true)=>actor.step("thinking","neutral",time,enabled);
    for(let i=0;i<70;i++)step(1/60);
    assert(step(.01)?.chin>.9);
    assert.equal(step(dt,dt!==.016),null);
    for(let i=0;i<700;i++)assert.equal(step(1/60),null);
  }
});
