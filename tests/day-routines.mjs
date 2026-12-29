import test from "node:test";
import assert from "node:assert/strict";
import {reactionPlayer,cues} from "../src/kai/backend/avatar/reactions.js";
import {period,planRoutine} from "../src/kai/backend/avatar/day-routines.js";
globalThis.document={hidden:false};
test("a seeded day has spaced routines across all four periods",()=>{
  let seed=700,hour=0,prior=null,end=-100,opening=-500;
  const counts={morning:0,afternoon:0,evening:0,night:0};
  const p=reactionPlayer(()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296),()=>hour);
  const a={time:0,currentEmotion:"neutral",currentActivity:"idle"};
  const room={props:true,window:true};
  for(let i=0;i<86400*5;i++){
    a.time=i/5;
    hour=Math.floor(a.time/3600);
    const pose=p.sample(a,true,1,.2,false,false,room);
    if(!p.name||prior===p.name)continue;
    assert(Object.values(pose).every(Number.isFinite));
    assert(a.time>=end-.001);
    if(period(hour)==="night")assert.notEqual(p.name,"phone");
    // A linked action starts less than six seconds after its opening ends.
    if(a.time-end<6){
      assert(end-cues[prior][1]-opening>=209.99);
      opening=end-cues[prior][1];
      counts[period(hour)]++;
    }
    prior=p.name;
    end=a.time+cues[p.name][1];
  }
  assert(Object.values(counts).every(n=>n>10));
});
function run(hour){
  const a={time:0,currentActivity:"idle",currentEmotion:"neutral",hour};
  const p=reactionPlayer(()=>0,()=>a.hour);
  const room={props:true,window:true};
  function at(time,auto=true,dt=.05,motion=1){
    a.time=time;
    a.pose=p.sample(a,auto,motion,dt,false,false,room);
    return p.name;
  }
  at(0);
  return {at,a,p,room};
}
test("local clock edges, invalid hours and stillness",()=>{
  assert.deepEqual([5,6,11,12,17,18,21,22,NaN,24].map(period),
    ["night","morning","morning","afternoon","afternoon","evening","evening","night",null,null]);
  for(const h of [8,14,19,23]){
    assert.equal(planRoutine(period(h),100,false,[],null,()=>true,()=>.91),undefined);
    assert.equal(planRoutine(period(h),23,false,[],null,()=>true,()=>0),undefined);
  }
});
for(const [h,first,second,end] of [[8,"stretch","tea",4],[14,"hairTuck","book",3],
  [19,"windowLook","sigh",4.5],[23,"sigh","doze",3.8]]){
  test("automatic pair at hour "+h,()=>{
    const {at,a}=run(h);
    assert.equal(at(100),first);
    assert.equal(at(100+end+.7),null);
    assert(a.pose.y<0);
    assert.equal(at(100+end+3.1),second);
    assert.equal(at(116),null);
  });
}
test("a friendly exchange or pat changes the opening, with a warm pause",()=>{
  for(const source of ["speech","pat","sad"]){
    const {at,p,a}=run(8);
    if(source==="pat")p.pat(1,1);
    else{
      a.currentEmotion=source==="sad"?"sad":"happy";
      a.currentActivity="speaking";at(1);
      a.currentActivity="idle";at(2);
    }
    a.currentEmotion="neutral";at(3);
    assert.equal(at(80),source==="sad"?"stretch":"softSmile");
    if(source!=="sad"){
      assert.equal(at(83.5),null);assert(a.pose.smile>.1);
      assert.equal(at(84.5),"tea");
    }
  }
});
test("noon lets the first cue finish and discards its morning follow-up",()=>{
  const {at,a}=run(11);
  assert.equal(at(100),"stretch");a.hour=12;
  assert.equal(at(102),"stretch");assert.notEqual(at(106),"tea");
});
test("an interrupted routine never resumes the queued prop",()=>{
  for(const reason of ["pat","hidden","off","gap","quiet","speaking","emotion","manual","motion","props"]){
    const {a,p,at,room}=run(14);
    assert.equal(at(100),"hairTuck");
    if(reason==="pat")p.pat(101,1);
    if(reason==="hidden"){p.visibility(true,10,101);p.visibility(false,18,101);}
    if(reason==="manual")p.start("nod",101);
    if(reason==="quiet")a.quietMode=true;
    if(reason==="speaking")a.currentActivity="speaking";
    if(reason==="emotion")a.currentEmotion="concerned";
    if(reason==="props")room.props=false;
    at(101,reason!=="off",reason==="gap"?2:.05,reason==="motion"?0:1);
    a.quietMode=false;a.currentActivity="idle";a.currentEmotion="neutral";
    for(let i=102;i<=112;i++)assert.notEqual(at(i),"book",reason);
  }
});
