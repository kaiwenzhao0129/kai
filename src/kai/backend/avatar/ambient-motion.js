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
      if (activity === "idle" && settled) {
        timer += dt;
        if (timer >= nextAt) {
          // A small held shift, then a return to centre. No synchronized loop.
          target = target === 0 ? (random() < 0.5 ? -1 : 1) : 0;
          timer = 0;
          nextAt = target ? 3 + random() * 3 : 9 + random() * 7;
        }
      } else {
        target = 0;
        timer = 0;
      }
      balance = approach(balance, target, 0.75, dt);
      let nod = 0;
      if (nodTime >= 0) {
        nodTime += dt;
        if (nodTime >= 0.85) nodTime = -1;
        else if (settled && emotion !== "angry" && emotion !== "sad")
          nod = Math.sin(Math.PI * nodTime / 0.85) * 0.022;
      }
      return { balance: reduced ? 0 : balance,
        nod, resting: resting && !reduced ? 0.018 : 0 };
    },
  };
}
