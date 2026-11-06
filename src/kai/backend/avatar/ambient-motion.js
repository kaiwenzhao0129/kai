// Small, frame-rate independent targets for the existing VRM pose layers.
// No camera, audio, network, or extra animation mixer is involved.
const approach = (value, target, rate, dt) =>
  value + (target - value) * (1 - Math.exp(-rate * dt));

export function createAmbientMotion(random = Math.random) {
  let activity = "idle";
  let emotion = "neutral";
  let balance = 0;
  let target = 0;
  let timer = 0;
  let nextAt = 9 + random() * 7;
  let nodTime = -1;
  let handClock = 0;
  let nextHandAt = 19 + random() * 14;
  let handSide = "right";
  let handElapsed = 0;
  let handPulse = 0;
  let handLevel = 0;

  return {
    setState(nextActivity, nextEmotion) {
      const next = ["idle", "listening", "thinking", "speaking"].includes(nextActivity)
        ? nextActivity : "idle";
      if (next !== activity) {
        // One acknowledgement as a reply begins, not a repeating talk loop.
        nodTime = next === "speaking" &&
          (activity === "listening" || activity === "thinking") ? 0 : -1;
        activity = next;
        target = 0;
        timer = 0;
        nextAt = 9 + random() * 7;
      }
      emotion = nextEmotion || emotion;
    },
    update(delta, { quiet = false, reduced = false, occupied = false,
                    resting = false } = {}) {
      const dt = Math.max(0, Math.min(delta, 0.05));
      const settled = !quiet && !reduced && !occupied && !resting;
      // Let a longer thinking pause carry a little posture variation too.
      // Listening stays composed, while thinking currently freezes the body.
      const canShift = (activity === "idle" || activity === "thinking") && settled;
      if (canShift) {
        timer += dt;
        if (timer >= nextAt) {
          // A small held shift, then a return to centre. No synchronized loop.
          target = target === 0 ? (random() < 0.5 ? -1 : 1) : 0;
          timer = 0;
          nextAt = target
            ? (activity === "thinking" ? 2.4 + random() * 1.6 : 3 + random() * 3)
            : (activity === "thinking" ? 7 + random() * 6 : 9 + random() * 7);
        }
      } else {
        target = 0;
        timer = 0;
      }
      // Scale the target, not the rendered value. Scaling the output made a
      // thinking-to-idle transition jump when the amplitude changed from 0.38
      // to 1 in one frame.
      const balanceTarget = target * (activity === "thinking" ? 0.38 : 1);
      balance = approach(balance, balanceTarget, 0.75, dt);
      if (activity === "idle" && settled) {
        handClock += dt;
        if (handElapsed === 0 && handClock >= nextHandAt) {
          handElapsed = dt;
          handSide = random() < 0.5 ? "left" : "right";
          nextHandAt = handClock + 24 + random() * 18;
        } else if (handElapsed > 0) {
          handElapsed += dt;
        }
        if (handElapsed > 0) {
          const progress = Math.min(1, handElapsed / 2.6);
          handPulse = Math.sin(Math.PI * progress);
          if (progress >= 1) {
            handElapsed = 0;
            handPulse = 0;
          }
        }
      } else {
        // An action interrupts the fidget; the hand layer itself eases back.
        handElapsed = 0;
        handPulse = 0;
      }
      handLevel = approach(handLevel, handPulse, 4.5, dt);
      if (reduced) handLevel = 0;
      let nod = 0;
      if (nodTime >= 0) {
        nodTime += dt;
        if (nodTime >= 0.85) nodTime = -1;
        else if (settled && emotion !== "angry" && emotion !== "sad")
          nod = Math.sin(Math.PI * nodTime / 0.85) * 0.022;
      }
      return { balance: reduced ? 0 : balance,
        nod, resting: resting && !reduced ? 0.018 : 0,
        hand: { left: !reduced && handSide === "left" ? handLevel : 0,
          right: !reduced && handSide === "right" ? handLevel : 0 } };
    },
  };
}
