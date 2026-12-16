import test from "node:test";
import assert from "node:assert/strict";
import { patPose, headSide } from "../src/kai/backend/avatar/pat-pose.js";
import { reactionPlayer } from "../src/kai/backend/avatar/reactions.js";
globalThis.document = { hidden: false };
const mk = () => ({
  time: 0, currentEmotion: "neutral", currentActivity: "idle",
  pointerGaze: { until: 0 }, gazeBase: { yaw: 0, pitch: 0 }, quietMode: false
});
const toPt = (lx, ly, rect, w, h, m) => ({
  clientX: rect.left + ((m.a * lx + m.c * ly + m.e) * rect.width) / w,
  clientY: rect.top + ((m.b * lx + m.d * ly + m.f) * rect.height) / h
});
test("patPose numeric bounds and endpoints", () => {
  for (const t of [-0.5, 0, 1.65, 2.5, NaN]) {
    for (const v of Object.values(patPose(t, 1))) assert.ok(Number.isFinite(v) && Math.abs(v) <= 1e-6);
  }
  for (const side of [-2, -1, 0, 1, 2, NaN]) {
    for (let t = 0.05; t < 1.65; t += 0.1) {
      const p = patPose(t, side);
      assert.ok(Number.isFinite(p.tilt) && Math.abs(p.tilt) <= 0.07 + 1e-9);
      assert.ok(Number.isFinite(p.y) && p.y >= 0 && p.y <= 0.018 + 1e-9);
      assert.ok(Number.isFinite(p.eyes) && Math.abs(p.eyes) <= 1);
      for (const k of ["blink", "smile", "blush", "heart"]) assert.ok(Number.isFinite(p[k]) && p[k] >= 0 && p[k] <= 1);
    }
  }
});
test("headSide inverse affine transform and bounds", () => {
  const rect = { left: 10, top: 20, width: 200, height: 300 }, w = 400, h = 600;
  const eyes = { l: 150, t: 220, tile: { width: 100, height: 40 } };
  const th = 0.2, sc = 1.2, c = Math.cos(th) * sc, s = Math.sin(th) * sc;
  const m = { a: c, b: s, c: -s, d: c, e: 24, f: -12 };
  const right = headSide(toPt(230, 200, rect, w, h, m), rect, w, h, m, eyes);
  const left = headSide(toPt(170, 200, rect, w, h, m), rect, w, h, m, eyes);
  assert.ok(typeof right === "number" && right > 0 && right <= 1);
  assert.ok(typeof left === "number" && left < 0 && left >= -1);
  assert.ok(Math.abs(right + left) < 1e-6);
  assert.equal(headSide(toPt(200, 500, rect, w, h, m), rect, w, h, m, eyes), null);
});
test("pet lifecycle, repeat taps, pause, and wink override", () => {
  const p = reactionPlayer(() => 0), a = mk();
  const step = (dt) => { a.time = +(a.time + dt).toFixed(4); return p.sample(a, true, true, dt); };
  p.pat(a.time, 0.8);
  for (let i = 0; i < 6; i++) {
    const out = step(0.1);
    assert.ok(out && Object.values(out).every((v) => typeof v !== "number" || Number.isFinite(v)));
    assert.equal(p.name, "pet");
  }
  p.pat(a.time, -0.7);
  step(0.1);
  assert.equal(p.name, "pet");
  globalThis.document.hidden = true;
  assert.ok(step(0.5));
  globalThis.document.hidden = false;
  for (let i = 0; i < 20; i++) step(0.1);
  assert.notEqual(p.name, "pet");
  p.pat(a.time, 0.5);
  step(0.05);
  assert.equal(p.name, "pet");
  p.start("wink", a.time);
  step(0.05);
  assert.equal(p.name, "wink");
});
