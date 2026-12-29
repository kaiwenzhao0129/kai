import test from "node:test";
import assert from "node:assert/strict";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";
import {activityDuration,choreography,placement} from "../src/kai/backend/avatar/room-activities.js";
globalThis.document={hidden:false};
function setup(name="book",age=5.5,manual=false){
  const p=reactionPlayer(()=>0,()=>14);
  const a={time:0,currentEmotion:"neutral"},room={props:true,window:true};
  function at(t,activity="idle",{auto=true,dt=.05,motion=1,tracking=false,voice=false}={}){
    a.time=10+age+t;a.currentActivity=activity;
    const pose=p.sample(a,auto,motion,dt,tracking,voice,room);
    assert(Object.values(pose).every(Number.isFinite));
    return p.name;
  }
  at(-age-1);p.start(name,10,manual);
  at(-.1);at(0,"listening");
  return {p,at,a,room};
}
test("one quiet hold after speech, then continue from the same page once",()=>{
  const {at,p}=setup();
  assert.equal(at(2,"thinking"),null);
  at(4,"speaking");at(4.2);at(4.4,"speaking");at(6);
  assert.equal(at(10.45),null);assert.equal(at(10.51),"book");
  assert.equal(p.continuation,"second");
  assert.equal(at(12,"speaking"),null);at(13);
  assert.equal(at(18),null);assert.equal(p.continuation,undefined);
});
test("only early tea, reading and window looks can continue",()=>{
  for(const [name,age,resume] of [["book",2,true],["book",8.3,false],["tea",.8,true],
     ["tea",2,false],["windowLook",2,true],["phone",1,false],["hairTuck",1,false],
     ["doze",1,false],["yawn",1,false],["stretch",1,false],["sleepyRub",1,false]]){
    const {p,at}=setup(name,age);at(2);at(6.6);
    assert.equal(!!p.continuation,resume,name);
    if(resume)assert.equal(p.name,name);
  }
  const {at,p}=setup("book",2,true);at(2);at(6.6);assert(!p.continuation);
});
test("long conversations, controls, mood changes and repeated interruptions clear recovery",()=>{
  for(const reason of ["late","quiet","motion","gap","pat","manual","hidden","lost","tracking",
    "preview","sad","pointer","voice","off","reset","second"]){
    const {p,at,a,room}=setup();
    if(reason==="late"){at(75,"thinking");at(76);at(81);assert(!p.continuation);continue;}
    at(2);
    if(reason==="pat")p.pat(a.time,1);
    if(reason==="manual")p.start("nod",a.time);
    if(reason==="hidden"){p.visibility(true,10,a.time);p.visibility(false,11,a.time);}
    if(reason==="lost")room.props=false;
    if(reason==="preview")room.preview=true;
    if(reason==="quiet")a.quietMode=true;
    if(reason==="pointer")a.pointerGaze={until:a.time+1.2};
    if(reason==="sad")a.currentEmotion="sad";
    if(reason==="reset")p.stop(a.time);
    at(3,reason==="second"?"thinking":"idle",{motion:reason==="motion"?0:1,
      dt:reason==="gap"?2:.05,auto:reason!=="off",tracking:reason==="tracking",voice:reason==="voice"});
    a.quietMode=false;a.currentEmotion="neutral";room.props=true;room.preview=false;
    at(3.5);at(7);at(9);assert(!p.continuation,reason);
  }
});
test("shorter reprises start and end at rest and never repeat a page turn",()=>{
  for(const [name,mode] of [["book","second"],["windowLook","return"],["tea","return"]]){
    const duration=activityDuration(name,mode);
    for(const t of [0,duration]){
      const f=choreography(name,t,-1,mode);
      assert.equal(placement(f),null);assert.equal(f.lean,0);assert.equal(f.look,0);
    }
    for(let t=0;t<duration;t+=1/60){
      const f=choreography(name,t,-1,mode);
      if(name==="book")assert.equal(f.turn,1);
      if(name==="windowLook")assert(Math.abs(f.yaw)<=.11);
    }
  }
});
