import test from "node:test";
import assert from "node:assert/strict";
import {turnExpression,conversationGestures} from "../src/kai/backend/avatar/conversation-gestures.js";

for(const fps of [15,30,60,120]){
  test("listening cues vary and leave quiet turns at "+fps+" fps",()=>{
    const f=turnExpression(()=>0),names=[];
    for(let i=0;i<12;i++){
      let name;
      for(let j=0;j<fps*4;j++){
        const r=f.step("listening","neutral",1/fps,true);
        if(r.name)name=r.name;
        assert.ok(Math.abs(r.gaze)<=.21&&Math.abs(r.tilt)<=.027&&r.lid<=.29);
        if(j<fps*.55)assert.equal(r.name,undefined);
        if(j===fps*4-1)assert.ok(Math.abs(r.gaze)+Math.abs(r.tilt)<.001);
      }
      names.push(name??"still");
      f.step("idle","neutral",1/fps,true);
    }
    assert.equal(new Set(names).size,4);
    for(let i=1;i<names.length;i++)assert.notEqual(names[i],names[i-1]);
    assert.ok(names.filter(n=>n==="still").length>=3);
  });
}
test("speech keeps mouth free, then releases a smile only on a suitable return",()=>{
  for(const mood of ["neutral","sad","angry"]){
    const f=turnExpression(()=>.3);
    for(let i=0;i<180;i++)assert.equal(f.step("speaking","neutral",1/60,true).smile,0);
    const frames=Array.from({length:90},()=>f.step("idle",mood,1/60,true));
    assert.equal(frames.some(r=>r.smile>.25),mood==="neutral");
  }
});
test("eyes lead and recenter before the head, with no replay after an interruption",()=>{
  for(const reason of ["manual","gap","bad clock","arm","emotion"]){
    const f=turnExpression(()=>0);
    const tick=()=>f.step("listening","neutral",1/60,true);
    const frames=Array.from({length:56},tick);
    assert.ok(frames.findIndex(r=>Math.abs(r.gaze)>.10)<frames.findIndex(r=>Math.abs(r.tilt)>.006));
    if(reason==="arm")f.step("listening","neutral",.016,true,true);
    else if(reason==="emotion")f.step("listening","sad",.016,true);
    else assert.deepEqual(f.step("listening","neutral",reason==="gap"?2:reason==="manual"?.016:NaN,reason!=="manual"),
      {gaze:0,pitch:0,tilt:0,lid:0,smile:0});
    assert.ok(Array.from({length:220},tick).every(r=>!r.name));
  }
});
test("repeated replies alternate open palms and leave every third opportunity free",()=>{
  const f=conversationGestures(()=>.5);
  const sequence=[];
  for(let i=0;i<6;i++){
    const frames=Array.from({length:180},()=>f.step("speaking","happy",1/60,true));
    const peak=frames.find(v=>v?.hand>.95||v?.leftHand>.95);
    sequence.push(!peak?"still":peak.hand>.95?"right":"left");
    for(let j=0;j<600;j++)f.step("idle","neutral",1/60,true);
  }
  assert.deepEqual(sequence,["right","left","still","right","left","still"]);
});
test("long neutral explanations use an occasional palm beat with alternating sides",()=>{
  const actor=conversationGestures(()=>.5),seen=[];
  for(let i=0;i<6;i++){
    const frames=Array.from({length:210},()=>actor.step("speaking","neutral",1/60,true));
    assert.ok(frames.slice(0,60).every(v=>!v));
    const peak=frames.find(v=>v?.hand>.95||v?.leftHand>.95);
    seen.push(!peak?"still":peak.hand>.95?"right":"left");
    for(let j=0;j<600;j++)actor.step("idle","neutral",1/60,true);
  }
  assert.deepEqual(seen,["still","left","still","still","right","still"]);
});
