import test from "node:test";
import assert from "node:assert/strict";
import {eyeActing} from "../src/kai/backend/avatar/eye-acting.js";
import {lids} from "../src/kai/backend/avatar/expression-layers.js";

const idle={activity:"idle",enabled:true,idle:60,look:0};
const avatar=(blinkPhase="idle",blinkWeight=0)=>({blinkPhase,blinkWeight,currentEmotion:"neutral"});

for(const fps of [15,39,60,120]){
  test("one recovery per blink at "+fps+" fps",()=>{
    const dt=1/fps;
    let count=0;
    const step=eyeActing(()=>{count++;return .5;},()=>23);
    let peaks=0,previous=0;
    for(let i=0;i<fps*60;i++){
      const t=(i%(fps*5))/fps;
      const a=t<.11?avatar("opening",1-t/.11):avatar();
      const {blink}=step(a,dt,idle);
      if(blink===1&&previous<1)peaks++;
      if(t>.05+dt)assert.ok(blink<1);
      if(t>0)assert.ok(blink<=previous);
      if(t>.32&&t<.85)assert.deepEqual(lids(blink,true),[1,0]);
      if(t>1.2)assert.equal(blink,0);
      previous=blink;
    }
    assert.equal(peaks,12);
    assert.equal(count,12);
  });
}

test("alert eyes recover first, rest varies only after the same close",()=>{
  function measure(activity,rnd){
    const step=eyeActing(()=>rnd,()=>14);
    const cue={...idle,activity};
    assert.equal(step(avatar("closing",.5),.03,cue).blink,.5);
    assert.equal(step(avatar("opening",1),.03,cue).blink,1);
    return step(avatar("opening",.3),.08,cue).blink;
  }
  assert.ok(measure("listening",1)<measure("idle",0));
  assert.ok(measure("idle",0)<measure("idle",1));
});

test("night softening requires sustained calm and releases on speech or interaction",()=>{
  for(const [hour,seconds,emotion,expected] of [[22,45,"neutral",.38],[5,60,"relaxed",.38],
    [6,60,"neutral",0],[21,60,"neutral",0],[23,44,"neutral",0],[23,60,"angry",0]]){
    const step=eyeActing(()=>.5,()=>hour);
    const cue={...idle,idle:seconds};
    step({...avatar("opening",1),currentEmotion:emotion},.02,cue);
    let out;
    for(let i=0;i<6;i++)out=step({...avatar(),currentEmotion:emotion},.08,cue);
    assert.equal(out.blink,expected);
    assert.equal(step(avatar(),.03,{...cue,activity:"speaking"}).blink,0);
    assert.equal(step(avatar(),.03,cue).blink,0);
  }
});

test("eyes lead the head, latch one side and release for direct gaze",()=>{
  for(const side of [-1,1]){
    let calls=0;
    const step=eyeActing(()=>{calls++;return side<0?0:1;});
    const cue={...idle,activity:"thinking",look:1};
    const first=step(avatar(),.016,cue);
    assert.equal(first.eyes,.42*side);
    assert.ok(first.pitch>0&&Math.abs(first.head)<.004);
    for(let i=0;i<30;i++)assert.equal(step(avatar(),.016,cue).eyes,first.eyes);
    assert.equal(calls,1);
    assert.deepEqual(step(avatar(),.016,{...cue,enabled:false}),{eyes:0,head:0,pitch:0,blink:0});
  }
});

test("authored lid poses exclude incidental blinks and suspended frames never replay",()=>{
  const step=eyeActing(()=>.5,()=>23);
  const manual={...idle,enabled:false,ownsLids:true};
  assert.equal(step(avatar("opening",1),.02,manual).blink,0);
  assert.equal(step(avatar("opening",.3),.08,idle).blink,.3);
  for(const dt of [NaN,Infinity,2]){
    step(avatar("opening",1),.02,idle);
    assert.equal(step(avatar(),dt,idle).blink,0);
    assert.equal(step(avatar(),.02,idle).blink,0);
  }
});
