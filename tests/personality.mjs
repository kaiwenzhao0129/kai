import test from "node:test";
import assert from "node:assert/strict";
import {chooseIdle} from "../src/kai/backend/avatar/idle-reactions.js";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";

globalThis.document={hidden:false};
function sweep(hour,idle=100,warm=false,mood="neutral",recent=[]){
  const counts={};
  for(let i=0;i<1000;i++){
    const name=chooseIdle(mood,recent,()=>i/1000,{hour,idle,warm});
    counts[name]=(counts[name]||0)+1;
  }
  return counts;
}

test("local clock boundaries, stillness and sustained idle",()=>{
  assert.deepEqual(sweep(5),sweep(22));
  assert.deepEqual(sweep(6),sweep(11));
  assert.deepEqual(sweep(12),sweep(17));
  assert.deepEqual(sweep(18),sweep(21));
  assert.ok(sweep(6).curious>sweep(12).curious);
  assert.ok(sweep(18).softSmile>sweep(12).softSmile);
  assert.ok(sweep(22).null>sweep(18).null);
  assert.ok(!sweep(17).yawn && !sweep(21).doze);
  assert.ok(!sweep(22,44).yawn && sweep(22,45).yawn);
  assert.ok(!sweep(23,89).doze && sweep(23,90).doze);
  assert.deepEqual(sweep(NaN),sweep(12));
  assert.equal(chooseIdle("__proto__",[],()=>1.2,{hour:NaN}),null);
});

test("warm interactions favor smiles, mood and repetition limits still win",()=>{
  assert.ok(sweep(14,15,true).softSmile>sweep(14,15).softSmile);
  assert.ok(sweep(14,15,true,"happy").giggle);
  assert.ok(!sweep(14,15,false,"happy").giggle);
  assert.ok(!sweep(23,100,true).wink && !sweep(23,100,true).doze);
  for(const h of [5,7,13,19,22]){
    const seen=sweep(h,100,true,"happy",["softSmile","wink"]);
    assert.ok(!seen.wink&&!seen.softSmile);
    for(const mood of [" SAD ","angry","annoyed","concerned"]){
      for(const warm of [false,true])
        assert.deepEqual(Object.keys(sweep(h,100,warm,mood)).sort(),["glance","null","sigh"]);
    }
  }
});

function session(hour,r,emotion="neutral"){
  const p=reactionPlayer(()=>r,()=>hour);
  const a={currentActivity:"idle",currentEmotion:emotion,time:0};
  const step=(time,activity="idle",auto=true,motion=true)=>{
    a.time=time;a.currentActivity=activity;
    p.sample(a,auto,motion,.05);
    return p.name;
  };
  step(0);
  return {p,a,step};
}

test("pat and friendly conversation leave a short, local playful window",()=>{
  const {p,step}=session(14,.8);
  p.pat(1,1);
  assert.equal(step(23),"wink");
  const cold=session(14,.8);
  cold.p.pat(1,1);
  assert.notEqual(cold.step(32),"wink");
  const chat=session(14,.8,"happy");
  chat.step(15,"speaking");chat.step(16);
  assert.equal(chat.step(21),"giggle");
  chat.p.pat(22,0);
  assert.ok(!["wink","giggle"].includes(chat.step(44)));
});

test("sleep respects conversation, touch, attention, motion and cooldown",()=>{
  for(const interrupt of ["speaking","listening","thinking"]){
    const {step}=session(23,.65);
    assert.equal(step(100),"doze");
    assert.equal(step(101,interrupt),null);
    step(104);
    assert.ok(!["doze","yawn"].includes(step(199)));
  }
  for(const action of ["pat","gaze","quiet","auto","motion"]){
    const {p,a,step}=session(23,.65);
    if(action==="pat")p.pat(99,0);
    if(action==="gaze")a.pointerGaze={until:101};
    if(action==="quiet")a.quietMode=true;
    assert.equal(step(100,"idle",action!=="auto",action!=="motion"),action==="pat"?"pet":null);
    a.quietMode=false;
    assert.ok(!["yawn","doze"].includes(step(125)));
  }
});
