import test from "node:test";
import assert from "node:assert/strict";
import {activities,choreography,placement,roomActivities,gripPose} from "../src/kai/backend/avatar/room-activities.js";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";
import {chooseIdle} from "../src/kai/backend/avatar/idle-reactions.js";
globalThis.document={hidden:false};

for(const fps of [15,30,60,120]){
  test("prop contact, mouth and eye clearance at "+fps+" fps",()=>{
    for(const name of ["tea","book","phone"]){
      let touches=0;
      for(let i=0;i<=activities[name][1]*fps;i++){
        const f=choreography(name,i/fps);
        const p=placement(f,381,3);
        if(!p)continue;
        if(name!=="tea")assert(p.y>=485);
        if(name==="tea"&&f.sip===1){assert.equal(p.y,381);touches++;}
        for(const sign of [1,-1]){
          const anchor=sign===1?p.right:p.left;
          if(!anchor)continue;
          for(const [w,h] of [[1280,960],[960,1280]]){
            const body={headX:.006,headY:-.003};
            const limb={base:{width:w},x:w/2-.11*h,y:.736*h,sign};
            const g=gripPose(limb,anchor,h,body,p.alpha);
            const x=sign*(g.ex-w/2-Math.sin(g.angle)*g.reach)-h*body.headX;
            const y=g.ey+Math.cos(g.angle)*g.reach-h*body.headY;
            assert(Math.hypot(x-anchor.x*h/1000,y-anchor.y*h/1000)<.5);
          }
        }
      }
      if(name==="tea")assert(touches>fps*.5);
    }
  });
}
test("window eyes lead head and mirror cleanly, reading eyes scan and return",()=>{
  const a=choreography("windowLook",.19),b=choreography("windowLook",.19,1);
  assert(a.yaw<-.12&&a.lean<.1&&a.pitch>0);
  assert.equal(a.yaw,-b.yaw);
  assert(choreography("windowLook",.8).tilt<0);
  assert(choreography("book",1.05).yaw<0&&choreography("book",2.3).yaw>0);
  assert(choreography("book",2.54).yaw<0);
  assert.equal(choreography("book",5.1).turn,1);
  assert(choreography("phone",2).tap>.9);
});
test("interruptions clear the lips, lower props and reset on pause or motion off",()=>{
  for(const name of Object.keys(activities)){
    const tick=roomActivities();
    tick(name,2,.016,true);
    let frame;
    for(let i=0;i<12;i++)frame=tick(null,0,1/60,true);
    if(name==="tea")assert(placement(frame).y>500);
    for(let i=0;i<15;i++)frame=tick(null,0,1/60,true);
    assert.equal(frame,null);
    for(const dt of [2,NaN,-1,.016]){
      tick(name,1,.016,true);
      assert.equal(tick(name,1,dt,dt!==.016),null);
    }
  }
});
test("autonomy respects room, mood, warmth, hour and individual cooldowns",()=>{
  function options(hour,room,emotion="neutral",warm=false){
    const hits=new Set();
    for(let i=0;i<500;i++){
      const name=chooseIdle(emotion,[],()=>i/500,{idle:100,hour,room,warm});
      if(Object.hasOwn(activities,name))hits.add(name);
    }
    return hits;
  }
  const room={now:120,ready:{},window:true,props:true};
  assert.equal(options(14,room).size,4);
  assert(!options(23,room).has("phone"));
  assert(!options(9,{...room,window:false}).has("windowLook"));
  assert(!options(9,{...room,ready:{book:200}}).has("book"));
  assert.equal(options(14,room,"sad").size,0);
  assert.equal(options(14,room,"happy",true).size,0);
  assert.equal(options(14,null).size,0);
});
test("speech and manual touch own the next pose",()=>{
  for(const name of Object.keys(activities)){
    const a={time:0,currentActivity:"idle",currentEmotion:"neutral"},p=reactionPlayer();
    p.sample(a,true,1,.016);p.start(name,0);
    a.time=1;p.sample(a,true,1,.016);
    assert.equal(p.name,name);
    p.sample(a,true,1,.016,false,true);
    assert.equal(p.name,null);
    p.start(name,1);p.pat(1.2,1);
    assert.equal(p.name,"pet");
  }
});
test("two hours of seeded idle activity respect cooldowns and the indoor window",()=>{
  for(const indoor of [true,false]){
    let seed=77;
    const p=reactionPlayer(()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296),()=>15);
    const a={time:0,currentActivity:"idle",currentEmotion:"neutral"},last={};
    let previous=null;
    for(let i=0;i<36000;i++){
      a.time=i/10;
      p.sample(a,true,1,.1,false,false,{props:true,window:indoor});
      if(previous!==p.name&&Object.hasOwn(activities,p.name)){
        assert(a.time-(last[p.name]??-Infinity)>=activities[p.name][2]-.001);
        last[p.name]=a.time;
      }
      previous=p.name;
    }
    assert(last.tea&&last.book&&last.phone);
    assert.equal(!!last.windowLook,indoor);
  }
});
