import test from "node:test";
import assert from "node:assert/strict";
import {portraitMeshes,portraitWidth,restoreRoom} from "../src/kai/backend/avatar/portrait-parts.js";

function node(name,children=[],visible=true){
  return {name,visible,isMesh:!children.length,traverseVisible(fn){
    if(this.visible){fn(this);for(const c of children)c.traverseVisible(fn);}
  }};
}

test("multi-material tee and gloves keep visible descendants and refresh on toggles",()=>{
  const a=node("cotton"),b=node("trim"),glove=node("paw"),skin=node("skin");
  const tee=node("long_t",[a,node("nested",[b])]);
  const layers={setId:"inuinubone",body:[node("rig",[skin])],clothing:[tee,glove]};
  assert.deepEqual(portraitMeshes(layers),{body:[skin],clothing:[a,b,glove],looseSleeves:[a,b]});
  b.visible=false;
  assert.deepEqual(portraitMeshes(layers).looseSleeves,[a]);
  tee.visible=false;
  assert.deepEqual(portraitMeshes(layers).clothing,[glove]);
  tee.visible=true;
  assert.deepEqual(portraitMeshes({...layers,setId:"other"}).looseSleeves,[]);
  assert.deepEqual(portraitMeshes(null),{body:[],clothing:[],looseSleeves:[]});
});

test("redraw the entire room after a new plate or target, then reuse the sides",()=>{
  for(const [width,height] of [[3440,1440],[5120,1440],[2595,1040],[1536,2048]]){
    const plate={room:{width,height},base:{width:portraitWidth(width,height)}};
    let cleared,drawn;
    const ctx={clearRect(...args){cleared=args;},drawImage(...args){drawn=args;}};
    const inset=restoreRoom(ctx,plate);
    assert.deepEqual(cleared,[0,0,width,height]);
    assert.equal(inset>0,width>height);
    restoreRoom(ctx,plate);
    assert.deepEqual(cleared,[inset,0,width-2*inset,height]);
    assert.deepEqual(drawn,[plate.room,...cleared,...cleared]);
    restoreRoom({...ctx},plate);
    assert.deepEqual(cleared,[0,0,width,height]);
  }
});
