import test from "node:test";
import assert from "node:assert/strict";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";
import {handMotion,armPose} from "../src/kai/backend/avatar/hand-motion.js";

globalThis.document={hidden:false};
const arm={x:267,y:736,wx:135,wy:957,length:251,base:{width:750}};
function session(hour=23,fps=60){
  const a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
  const player=reactionPlayer(()=>0,()=>hour),right=handMotion(),left=handMotion();
  function step(dt=1/fps,auto=true,enabled=true){
    a.time+=dt;
    const cue={...player.sample(a,auto,enabled?1:0,dt)};
    const r=right(cue,dt,enabled);
    const l=left({hand:cue.leftHand,tuck:cue.tuck,brush:cue.brush,stretch:cue.stretch},dt,enabled);
    return {cue,r,l,name:player.name};
  }
  step(0);
  return {a,player,step,at:t=>{a.time=t-1/fps;return step().name;}};
}
test("idle player chooses by hour and time since interaction without a manual request",()=>{
  for(const [hour,seconds,name] of [[14,25,"hairTuck"],[8,55,"stretch"],[23,65,"sleepyRub"],[5,90,"sleepyRub"],[6,90,"stretch"]]){
    assert.equal(session(hour).at(seconds),name);
  }
  const s=session(23);
  s.player.pat(85,1);
  assert(!["stretch","sleepyRub","hairTuck"].includes(s.at(100)));
  for(const mood of ["angry","sad","concerned"]){
    const m=session(23);m.a.currentEmotion=mood;
    assert(!["stretch","sleepyRub","hairTuck"].includes(m.at(100)));
  }
});
test("two simulated idle hours respect spacing and per-action cooldowns",()=>{
  const limits={hairTuck:75,stretch:150,sleepyRub:135};
  for(const hour of [9,23]){
    const s=session(hour,15),last={};
    let previous=null,any=-Infinity;
    for(let i=0;i<3600*15;i++){
      const {name}=s.step();
      if(name!==previous&&limits[name]){
        assert(s.a.time-any>=39.99);
        assert(s.a.time-(last[name]??-Infinity)>=limits[name]-.01);
        any=last[name]=s.a.time;
      }
      previous=name;
    }
    assert(last.hairTuck&&last.stretch);
    assert.equal(!!last.sleepyRub,hour===23);
  }
});
for(const fps of [15,30,60,120]){
  test("stretch leads, hair clears face, sleepy eyes close before contact at "+fps+" fps",()=>{
    for(const name of ["stretch","hairTuck","sleepyRub"]){
      const s=session(23,fps);s.player.start(name,0);
      let firstR,firstL,contacts=0,positive=false,cycles=0,frame;
      for(let i=0;i<5*fps;i++){
        frame=s.step();
        const {cue,r,l}=frame;
        if(r?.lift>.5)firstR??=i;
        if(l?.lift>.5)firstL??=i;
        const g=name==="hairTuck"?l:r;
        if(!g)continue;
        const p=armPose(arm,g,1000,0);
        const x=p.ex-p.reach*Math.sin(p.angle)-158*p.scale*Math.sin(p.hand);
        const y=p.ey+p.reach*Math.cos(p.angle)+158*p.scale*Math.cos(p.hand);
        assert(Number.isFinite(x+y));
        if(y<350){
          contacts++;
          if(name==="sleepyRub")assert(cue.blink>.86);
          if(name==="hairTuck")assert(x<282);
        }
        if(g.circle>.25&&!positive){cycles++;positive=true;}
        if(g.circle<0)positive=false;
      }
      assert(contacts>0);
      if(name==="stretch")assert((firstL-firstR)/fps>=.05);
      if(name==="sleepyRub")assert.equal(cycles,2);
      assert(!frame.r&&!frame.l);
    }
  });
}
test("speech, touch, attention, motion settings and clock gaps interrupt automatic routines",()=>{
  for(const kind of ["speaking","listening","thinking","pat","gaze","off","gap","motion"]){
    const s=session();assert.equal(s.at(90),"sleepyRub");
    for(let i=0;i<70;i++)s.step();
    if(kind==="pat")s.player.pat(s.a.time,-1);
    if(kind==="gaze")s.a.pointerGaze={until:100};
    if(["speaking","listening","thinking"].includes(kind))s.a.currentActivity=kind;
    const f=s.step(kind==="gap"?2:1/60,kind!=="off",kind!=="motion");
    assert.equal(f.name,kind==="pat"?"pet":null);
    for(let i=0;i<50;i++)s.step();
    assert(!s.step().r);
  }
});
