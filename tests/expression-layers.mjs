import test from "node:test";
import assert from "node:assert/strict";
import {expressionLayers,faceBoundary,drawMood,lids} from "../src/kai/backend/avatar/expression-layers.js";

const cue={blink:0,blinkLeft:0,aa:0,oh:0,happy:0,laugh:0,smile:0};
const avatar=()=>({currentActivity:"idle",currentEmotion:"happy",visemeCurrent:{},exprCurrent:{happy:1},blinkWeight:0});
for(const fps of [15,39,60,120]){
  test("Joy settles without retriggering at "+fps+" FPS",()=>{
    const a=avatar(),frame=expressionLayers();
    const tick=()=>frame(a,cue,1/fps,1,true);
    assert.equal(tick().open,1);
    for(let i=0;i<fps;i++)tick();
    const s=tick();
    assert(s.smile>.99&&s.eyes===0&&s.open===0);
    a.currentEmotion="neutral";a.exprCurrent.happy=0;
    for(let i=0;i<fps;i++)tick();
    assert(tick().smile<.01);
  });
  test("Voice wins, then smile returns at "+fps+" FPS",()=>{
    const a=avatar(),frame=expressionLayers();
    const tick=()=>frame(a,{...cue,laugh:1,happy:1},1/fps,1,true);
    a.currentActivity="speaking";
    const s=tick();
    assert.equal(s.mouth+s.open+s.smile,0);
    assert.equal(s.eyes,1);
    a.currentActivity="idle";a.visemeCurrent.aa=.35;
    assert.equal(tick().open,0);
    a.visemeCurrent.aa=0;
    const first=tick().open;
    assert(first>0&&first<1);
    for(let i=0;i<fps*.15;i++)tick();
    assert.equal(tick().open,1);
  });
}
test("A wink keeps its other eye open during an automatic blink",()=>{
  const s=expressionLayers()({...avatar(),blinkWeight:1},{...cue,blinkLeft:1},.02,1,true);
  assert.equal(s.wink,1);assert.equal(s.blink+s.eyes,0);
});
test("Pause and reduced motion skip the initial burst",()=>{
  for(const [dt,enabled] of [[2,true],[.02,false]]){
    const s=expressionLayers()(avatar(),cue,dt,1,enabled);
    assert.equal(s.open+s.eyes,0);
  }
});
test("A genuine half lid replaces the double lash crossfade",()=>{
  assert.deepEqual(lids(.5,true),[1,0]);
  assert.deepEqual(lids(1,true),[1,1]);
  assert.deepEqual(lids(0,true),[0,0]);
});
test("Eye-only paint never enters the voice region",()=>{
  const blink={t:238,tile:{width:145,height:52}},aa={t:290,tile:{height:57}};
  const edge=faceBoundary({blink,aa});
  assert(edge>290&&edge<305);
  const calls=[];
  drawMood({drawImage(...args){calls.push(args)}},{tile:{height:109,width:145},t:238,l:576},edge,1,0);
  assert.equal(calls.length,1);assert.equal(calls[0][6]+calls[0][8],edge);
  assert.equal(faceBoundary({blink}),null);
});
