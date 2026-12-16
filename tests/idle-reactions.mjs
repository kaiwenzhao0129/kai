import test from "node:test";
import assert from "node:assert/strict";
import { chooseIdle, softSmile } from "../src/kai/backend/avatar/idle-reactions.js";
import { reactionPlayer } from "../src/kai/backend/avatar/reactions.js";

globalThis.document = { hidden: false };
const mk = (o = {}) => ({
  time: 0, currentEmotion: "happy", currentActivity: "idle",
  pointerGaze: { until: 0 }, gazeBase: { yaw: 0, pitch: 0 }, quietMode: false, ...o
});
const run = (p, a, n, dt = 0.1) => {
  const seen = [];
  for (let i = 0; i < n; i++) {
    a.time = +(a.time + dt).toFixed(4);
    const out = p.sample(a, true, true, dt);
    if (out) for (const v of Object.values(out)) if (typeof v === "number") assert.ok(Number.isFinite(v));
    if (p.name) seen.push(p.name);
  }
  return seen;
};

test("hostile mood names and recent exclusions", () => {
  for (const bad of ["", " ", "SAD", "Angry", "__proto__", "constructor", "<x>", 123, null]) {
    const c = chooseIdle(bad, ["sigh", "glance"], () => 0);
    assert.ok(c === null || typeof c === "string");
    assert.notEqual(c, "toString");
  }
  for (const m of ["sad", "angry", "SAD", "Angry"]) {
    for (let i = 0; i < 10; i++) assert.ok(!["softSmile", "nod"].includes(chooseIdle(m, [], () => i / 10)));
  }
});

test("softSmile endpoints and finite channels", () => {
  for (const t of [0, 1, -1, 2, NaN, Infinity]) {
    const s = softSmile(t);
    for (const k of ["smile", "tilt", "y", "blush"]) assert.ok(Number.isFinite(s[k]) && Math.abs(s[k]) <= 1e-6);
  }
  const mid = softSmile(0.5);
  for (const k of ["smile", "tilt", "y", "blush"]) assert.ok(Number.isFinite(mid[k]) && mid[k] > 0 && mid[k] <= 1);
});

test("happy idle triggers softSmile after 9s and survives long run", () => {
  const p = reactionPlayer(() => 0), a = mk();
  assert.ok(!run(p, a, 89, 0.1).includes("softSmile"));
  assert.ok(run(p, a, 20, 0.1).includes("softSmile"));
  assert.ok(run(p, a, 1200, 0.1).length > 0);
});

test("manual precedence, speech/gaze interruption, cooldown after pause", () => {
  const p = reactionPlayer(() => 0), a = mk(), p2 = reactionPlayer(() => 0), a2 = mk();
  for (let i = 0; i < 110 && p.name !== "softSmile"; i++) run(p, a, 1, 0.1);
  assert.equal(p.name, "softSmile");
  p.start("nod", a.time);
  run(p, a, 1, 0.05);
  assert.equal(p.name, "nod");
  for (let i = 0; i < 110 && p2.name !== "softSmile"; i++) run(p2, a2, 1, 0.1);
  assert.equal(p2.name, "softSmile");
  a2.currentActivity = "speaking";
  run(p2, a2, 5, 0.1);
  assert.notEqual(p2.name, "softSmile");
  a.currentActivity = "idle";
  a.pointerGaze = { until: a.time + 5 };
  a.gazeBase = { yaw: 0.4, pitch: 0.2 };
  const gazeRun = run(p, a, 100, 0.1);
  assert.ok(!gazeRun.includes("glance") && !gazeRun.includes("curious"));
  a.pointerGaze = { until: 0 };
  a.gazeBase = { yaw: 0, pitch: 0 };
  globalThis.document.hidden = true;
  run(p, a, 5, 2.0);
  globalThis.document.hidden = false;
  assert.equal(run(p, a, 15, 0.1).length, 0);
  assert.ok(run(p, a, 110, 0.1).length > 0);
});

test("recent reactions are skipped and a pause never retries every frame",()=>{
  assert.equal(chooseIdle("happy",["softSmile","nod"],()=>0),"curious");
  assert.equal(chooseIdle("neutral",["glance","curious"],()=>0),"nod");
  assert.equal(chooseIdle("sad",["sigh","glance"],()=>0),"sigh");
  for(const mood of ["sad","angry","annoyed","concerned"]){
    for(let i=0;i<100;i++)assert([null,"sigh","glance"].includes(chooseIdle(mood,[],()=>i/100)));
  }
  let calls=0;
  const player=reactionPlayer(()=>++calls===1?0:.95);
  assert.deepEqual(run(player,mk(),130),[]);
  assert.equal(calls,3);
});

test("mood changes and explicit gaze interrupt auto poses only",()=>{
  for(const change of [{currentEmotion:"sad"},{pointerGaze:{until:20}},{quietMode:true},{restingTogether:true}]){
    const p=reactionPlayer(()=>0),a=mk();
    run(p,a,100);
    assert.equal(p.name,"softSmile");
    Object.assign(a,change);
    run(p,a,1);
    assert.equal(p.name,null);
    p.start("wink",a.time);
    run(p,a,1);
    assert.equal(p.name,"wink");
  }
});
