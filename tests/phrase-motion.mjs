import test from "node:test";
import assert from "node:assert/strict";
import {phraseMotion} from "../src/kai/backend/avatar/conversation-motion.js";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";

function trial(fps){
  const a={currentActivity:"speaking",visemeCurrent:{aa:0}};
  const p=phraseMotion();
  let time=0,prior=0;
  const starts=[];
  function run(seconds,level,interrupt=false){
    const rows=[];
    for(let i=0;i<Math.round(seconds*fps);i++){
      time+=1/fps;
      const v=typeof level==="function"?level(i/fps):level;
      a.visemeCurrent.aa=v;
      const s=p.step(a,1/fps,true,interrupt);
      assert.equal(a.visemeCurrent.aa,v);
      assert.ok(s.lean>=0&&s.lean<=1&&s.beat>=0&&s.beat<=1&&Math.abs(s.tilt)<=.015);
      if(s.beat>0&&prior===0)starts.push(time);
      prior=s.beat;
      rows.push(s);
    }
    return rows;
  }
  return {a,p,run,starts};
}

for(const fps of [15,39,60,120]){
  test("phrase boundaries and rapid syllables at "+fps+" fps",()=>{
    const {run,starts}=trial(fps);
    run(.8,0,true);
    const first=run(3,t=>Math.floor(t/.14)%2?.1:.8);
    assert.equal(starts.length,1);
    assert.ok(Math.max(...first.map(s=>s.beat))>.6);
    const gap=run(.15,0);
    assert.ok(gap.at(-1).lean>.85*first.at(-1).lean);
    run(1,.8);assert.equal(starts.length,1);
    run(.65,0);
    const second=run(1,.75);
    assert.equal(starts.length,2);
    assert.ok(first.some(s=>s.tilt>0)&&second.some(s=>s.tilt<0));
    assert.equal(run(4,0).at(-1).lean,0);
  });
  test("relative emphasis, manual priority and no replay at "+fps+" fps",()=>{
    const {run,starts}=trial(fps);
    run(4,.35);assert.equal(starts.length,1);
    run(.32,.8);assert.equal(starts.length,2);
    assert.ok(starts[1]-starts[0]>=1.1);
    const fade=run(.2,.8,true).at(-1);
    assert.ok(fade.lean<.01&&fade.beat<.01);
    run(2,.85);assert.equal(starts.length,2);
  });
}

test("short bursts, cancellation, reduced motion and long gaps",()=>{
  const {run,p,a,starts}=trial(60);
  run(.06,1);run(.8,0);assert.equal(starts.length,0);
  for(const flag of ["quietMode","restingTogether","consolidationActive"]){
    run(.4,.9);a[flag]=true;
    assert.equal(p.step(a,.05).lean,0);a[flag]=false;
  }
  run(.3,.8);
  for(const state of [p.step(a,.1,false),p.step(a,2),p.step(a,NaN)]){
    assert.deepEqual(state,{beat:0,lean:0,tilt:0});
  }
  p.reset();run(1,NaN);run(1,Infinity);
});

test("late audio playback blocks idle cues without rewriting the feed",()=>{
  globalThis.document={hidden:false};
  const a={currentActivity:"idle",currentEmotion:"happy",time:0};
  const p=reactionPlayer(()=>0);
  p.sample(a,true,1,.1);
  a.time=15;p.sample(a,true,1,.1,false,true);
  assert.equal(p.name,null);assert.equal(a.currentActivity,"idle");
  p.start("wink",15);p.sample(a,true,1,.1,false,true);
  assert.equal(p.name,"wink");
});
