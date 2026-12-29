import test from "node:test";
import assert from "node:assert/strict";
import {handMotion,armPose} from "../src/kai/backend/avatar/hand-motion.js";
import {reactionPlayer} from "../src/kai/backend/avatar/reactions.js";

globalThis.document={hidden:false};
const arm={x:267,y:736,wx:135,wy:957,length:251,base:{width:750}};
function rig(fps=60){
  const player=reactionPlayer(()=>.5),move=handMotion();
  const a={time:0,currentActivity:"idle",currentEmotion:"neutral"};
  const dt=1/fps;
  player.sample(a,true,1,dt);
  return {a,player,start:name=>player.start(name,a.time),
    frame(){
      a.time+=dt;
      const cue=player.sample(a,true,1,dt);
      const g=move(cue,dt,true);
      return g&&{...g,...armPose(arm,g,1000,.004)};
    }};
}
for(const fps of [15,30,60,120]){
  test("wave tapers, clears face and returns to rest at "+fps+" fps",()=>{
    const r=rig(fps);r.start("hello");
    const peaks=[];let prev=0,rising=false;
    for(let i=0;i<fps*3.5;i++){
      const p=r.frame();
      if(i>fps*3.25)assert.equal(p,null);
      if(!p)continue;
      assert(p.wave);
      if(p.arc<prev&&rising&&prev>.15)peaks.push(prev);
      rising=p.arc>prev;prev=p.arc;
      if(p.lift>.98){
        const x=p.ex-p.reach*Math.sin(p.angle)-150*Math.sin(p.hand);
        assert(x>15&&x<210);
      }
    }
    assert(peaks.length>=2&&peaks[0]>peaks.at(-1));
  });
}
test("interrupted wave changes hands smoothly through a relaxed pose",()=>{
  const r=rig();r.start("hello");
  for(let i=0;i<70;i++)r.frame();
  r.start("grateful");
  let last=1;
  for(let i=0;i<60;i++){
    const p=r.frame(),v=p?(p.wave?1:-1)*p.lift:0;
    assert(Math.abs(v-last)<.08);
    last=v;
  }
  assert(last<-.98);
});
test("chest and laugh heights differ and speech releases the shy hand",()=>{
  for(const name of ["grateful","adore","giggle"]){
    const r=rig();r.start(name);
    let p;
    for(let i=0;i<60;i++)p=r.frame();
    assert(!p.wave&&p.lift>.98);
    const fingertip=p.ey+p.reach*Math.cos(p.angle)+150*Math.cos(p.hand);
    assert(name==="giggle"?fingertip>.35*1000&&fingertip<420:fingertip>450&&fingertip<550);
    if(name==="giggle"){
      r.a.currentActivity="speaking";
      for(let i=0;i<40;i++)p=r.frame();
      assert.equal(p,null);
    }
  }
});
test("quiet, sad, hidden and disabled motion suppress the wave",()=>{
  for(const props of [{quietMode:true},{currentEmotion:"sad"},{restingTogether:true},{consolidationActive:true},{hidden:true}]){
    const r=rig();Object.assign(r.a,props);document.hidden=!!props.hidden;
    r.start("hello");
    for(let i=0;i<90;i++)assert.equal(r.frame(),null);
    document.hidden=false;
  }
  const move=handMotion();
  for(const dt of [NaN,Infinity,-1,2,.01]){
    assert(move({hand:1},.1,true));
    assert.equal(move({hand:1},dt,dt!==.01),null);
    assert.equal(move({hand:NaN},.1,true),null);
  }
});
test("return greeting waves once and respects cooldown",()=>{
  const r=rig();
  const away=t=>{r.player.visibility(true,t,r.a.time);r.player.visibility(false,t+9,r.a.time)};
  away(0);
  assert(Array.from({length:120},r.frame).some(p=>p?.wave));
  away(10);
  assert(Array.from({length:120},r.frame).every(p=>!p));
});
