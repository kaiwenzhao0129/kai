import test from "node:test";
import assert from "node:assert/strict";
import {screenSize,portraitWidth} from "../src/kai/backend/avatar/portrait-parts.js";

test("native pixels for Venus, 21:9, 32:9 and UHD",()=>{
  for(const [w,h] of [[2048,1536],[1536,2048],[3440,1440],[5120,1440],[3840,2160],[2595,1040]]){
    assert.deepEqual(screenSize(w,h),{w,h});
    const strip=portraitWidth(w,h);
    assert.equal((w-strip)%2,0);
    assert.ok(strip<=w&&strip>=Math.min(w,h*1.28)&&strip<h*1.28+2);
  }
});
test("large canvases respect memory bounds and hidden screens wait for resize",()=>{
  assert.deepEqual(screenSize(0,1440),{w:0,h:0});
  for(const [x,y] of [[7680,4320],[12000,2400],[4400,6000]]){
    const {w,h}=screenSize(x,y);
    assert.ok(w*h<=3840*2160&&Math.max(w,h)<=5120);
    assert.ok(Math.abs(w/h-x/y)<.005);
  }
});
