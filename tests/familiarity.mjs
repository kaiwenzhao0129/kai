import test from "node:test";
import assert from "node:assert/strict";
import {familiarity,memoryKey} from "../src/kai/backend/avatar/familiarity.js";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";
import {planRoutine} from "../src/kai/backend/avatar/day-routines.js";
globalThis.document={hidden:false};
function tab(){
  const {train,time,db}=setup();
  const memory=train("pat");memory.dismiss();
  const p=reactionPlayer(()=>.99,()=>14);
  const a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
  const room={memory,wall:0};
  function step(t,options={}){
    a.time=t;room.wall=1801+t;
    return p.sample(a,options.auto!==false,options.motion??1,options.dt??.05,false,false,room);
  }
  p.sample(a,true,1,.05,false,false,room);
  function hide(seconds){
    p.visibility(true,1,0,memory);
    time.now+=Math.floor(seconds/60);
    p.visibility(false,1+seconds,0,memory);
  }
  return {memory,p,a,step,room,hide,count:()=>JSON.parse(db.get(memoryKey)).hello};
}
test("one personalized cue replaces the short wave on long tab return",()=>{
  const {p,hide,step,memory,count}=tab();
  hide(1800);
  for(let i=1;i<=3;i++)p.visibility(false,1801+i/100,0,memory);
  assert.equal(step(.6).smile,0);
  assert.equal(count(),0);step(1.3);
  assert.equal(p.name,"grateful");assert(count()>0);assert(!memory.pending);
  step(4);assert.equal(p.name,null);
  p.visibility(true,1806,4,memory);p.visibility(false,1816,4,memory);
  assert(step(4.7).smile<.01);
});
test("fresh hidden marker required, brief swaps ignored, ordinary wave preserved",()=>{
  for(const duration of [-2,0,3,8,1199]){
    const {hide,step,p,memory,count}=tab();hide(duration);
    const pose=step(.68);
    assert.equal(pose.smile>0,duration>=8);
    assert(!memory.pending);assert.equal(count(),0);
    p.visibility(false,5400,1,memory);assert(!memory.pending);
  }
});
test("late frames, changed mood and occupied returns leave no delayed greeting",()=>{
  for(const reason of ["speech","sad","motion","pointer","late","quiet","auto","preview"]){
    const {hide,step,p,a,memory,room,count}=tab();hide(1800);
    if(reason==="speech")a.currentActivity="listening";
    if(reason==="sad")a.currentEmotion="sad";
    if(reason==="pointer")a.pointerGaze={until:1};
    if(reason==="quiet")a.quietMode=true;
    room.preview=reason==="preview";
    step(reason==="late"?7:.1,{auto:reason!=="auto",motion:reason==="motion"?0:1});
    assert(!memory.pending,reason);
    room.preview=false;a.currentActivity="idle";a.currentEmotion="neutral";a.quietMode=false;
    step(7.1);step(8.5);assert.equal(p.name,null);assert.equal(count(),0);
  }
});
test("preview leaves storage, cooldown, arrival and random draws intact",()=>{
  const {train,db}=setup(),memory=train("pat");
  const before=db.get(memoryKey);
  let draws=0;
  const p=reactionPlayer(()=>{draws++;return .5;},()=>8);
  const a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
  const frame=t=>{a.time=t;return p.sample(a,true,1,.05,false,false,{memory});};
  frame(0);const original=draws;
  for(const h of [8,14,19,23]){
    const name=memory.preview(h);
    assert.equal(name,h===23?"softSmile":h===14?"grateful":"heartfelt");
    assert(p.preview(name,a.time,h));
    const f=frame(a.time+.18);
    assert(Object.values(f).every(Number.isFinite));
    assert.equal(db.get(memoryKey),before);
    p.endPreview();assert.equal(p.name,null);
  }
  assert.equal(draws,original);
  assert.equal(memory.pending,true);
  frame(1.3);assert.equal(p.name,"heartfelt");
});
test("familiar mornings and afternoons reflect the interaction pattern",()=>{
  const {train,open,time}=setup();
  const m=train("pat");m.learn("pat");time.now+=30;
  assert.equal(open().greeting(8),"welcome");
  assert.equal(open().preview(14),"grateful");
  const chat=setup().train("chat");
  assert.equal(chat.greeting(14),"leftWave");
  assert.equal(chat.preview(19),"hello");
});
test("nighttime preview is quieter and longer than morning",()=>{
  const peaks=[];
  for(const hour of [8,23]){
    const p=reactionPlayer(()=>.99,()=>hour),a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
    const sample=()=>p.sample(a,true,1,1/60);
    sample();p.preview("softSmile",0,hour);
    let smile=0,blink=0;
    for(let i=1;i<300&&p.previewing;i++){
      a.time=i/60;
      const f=sample();
      smile=Math.max(smile,f.smile);blink=Math.max(blink,f.blink);
    }
    peaks.push({smile,blink,duration:a.time});
  }
  assert(peaks[0].duration<peaks[1].duration);
  assert(peaks[1].smile<peaks[0].smile*.7);
  assert(peaks[1].blink>.4&&peaks[1].blink<.5);
});
test("a new gaze, speech, hidden tab or reduced motion ends the preview",()=>{
  for(const reason of ["gaze","speech","hide","reduce"]){
    const a={time:0,currentActivity:"idle",currentEmotion:"neutral",pointerGaze:{until:3}};
    const p=reactionPlayer();p.sample(a,true,1,.01);
    assert(p.preview("hello",0,8,a.pointerGaze));
    a.time=.1;p.sample(a,true,1,.1);assert(p.previewing);
    if(reason==="gaze")a.pointerGaze={until:4};
    if(reason==="speech")a.currentActivity="speaking";
    if(reason==="hide")p.visibility(true,20,.1);
    a.time=.2;p.sample(a,true,reason==="reduce"?0:1,.1);
    assert(!p.previewing,reason);
  }
});
function setup(){
  const db=new Map(),time={now:30000000};
  const storage={getItem:k=>db.get(k)??null,setItem:(k,v)=>db.set(k,v),removeItem:k=>db.delete(k)};
  const open=()=>familiarity(()=>storage,()=>time.now);
  const m=open();
  function train(name,hour=8){
    m.enable(true);m.learn(name,hour);time.now+=3;m.learn(name,hour);time.now+=30;
    return open();
  }
  return {m,open,time,db,train,storage};
}
test("opt in only, bounded counts, no arbitrary content, one record, deletion",()=>{
  const {m,db,time,open}=setup();
  m.learn("pat");assert.equal(db.size,0);
  m.enable(true);
  m.learn("a message",8);
  for(let i=0;i<60;i++)m.learn("pat");
  const read=()=>JSON.parse(db.get(memoryKey));
  assert.equal(read().scores[0],3);
  for(let i=0;i<60;i++){time.now+=3;m.learn("pat");}
  assert.equal(read().scores[0],12);
  assert.equal(db.size,1);assert(!db.get(memoryKey).includes("message"));
  const other=open();
  m.enable(false);other.learn("pat");assert.equal(db.size,0);
  assert.equal(open().enabled,false);
});
test("different returns, nighttime restraint and cooldown across windows",()=>{
  for(const [name,hour,expected] of [["pat",8,"heartfelt"],["chat",18,"hello"],["pat",23,"softSmile"],["book",14,"softSmile"]]){
    const {train,open}=setup(),m=train(name),other=open();
    assert.equal(m.greeting(hour),expected);
    assert.equal(other.greeting(hour),undefined);
    assert.equal(open().pending,false);
  }
});
test("favorites are per period, decay, respect cooldowns and leave quiet slots",()=>{
  const {train,open,time}=setup(),m=train("tea");
  assert.equal(m.favorite("morning"),"tea");
  assert.equal(m.favorite("evening"),undefined);
  const sample=(r,allow=()=>true)=>planRoutine("morning",90,false,[],null,allow,()=>r,m.favorite("morning"));
  assert.deepEqual(sample(.72),["stretch","tea"]);
  assert(!sample(.72,n=>n!=="tea").includes("tea"));
  assert.equal(sample(.92),undefined);
  time.now+=1440*3;assert.equal(open().favorite("morning"),undefined);
  time.now+=1440*12;assert.equal(open().pending,false);
});
test("corruption, denied storage, clock rollback and stale tabs fail quietly",()=>{
  const {db,open,train,time,storage}=setup();
  train("chat");time.now-=60;assert.equal(open().pending,false);
  for(const raw of ["{","[]","null","a".repeat(513)]){
    db.set(memoryKey,raw);assert(open().failed);
  }
  const m=open();m.enable(false);assert.equal(db.size,0);
  storage.setItem=()=>{throw Error()};m.enable(true);assert(m.failed&&!m.enabled);
  assert(familiarity(()=>{throw Error()}).failed);
});
test("the greeting yields to user activity, mood and motion settings",()=>{
  for(const mode of ["normal","listening","sad","motion","quiet","auto","tracking"]){
    const {train}=setup(),memory=train("chat");
    const p=reactionPlayer(()=>.99,()=>8);
    const a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
    const at=t=>{a.time=t;p.sample(a,mode!=="auto",mode==="motion"?0:1,.016,mode==="tracking",false,{memory});};
    at(0);
    if(mode==="listening")a.currentActivity=mode;
    if(mode==="sad")a.currentEmotion=mode;
    if(mode==="quiet")a.quietMode=true;
    at(1.5);assert.equal(p.name,mode==="normal"?"hello":null);
    assert.equal(memory.pending,false);
    a.currentActivity="speaking";at(1.7);assert.equal(p.name,null);
  }
});
test("only friendly completed exchanges teach the next greeting",()=>{
  for(const emotion of ["happy","neutral","concerned"]){
    const {m,time,open}=setup();m.enable(true);
    const p=reactionPlayer(()=>0,()=>14),a={time:0,currentEmotion:emotion};
    for(const activity of ["speaking","idle","speaking","idle"]){
      a.currentActivity=activity;a.time+=.1;time.now+=2;
      p.sample(a,true,1,.1,false,false,{memory:m});
    }
    time.now+=25;
    assert.equal(open().greeting(14),emotion==="happy"?"leftWave":undefined);
  }
});
