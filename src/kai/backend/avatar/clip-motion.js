// Small clip envelope shared by body.js. The avatar's procedural pose remains
// the base each frame; sampled clip quaternions are blended onto selected bones.
export const CLIP_ACTIONS = ["idle", "walk", "sit"];
export const validClipFile = (name) => typeof name === "string" &&
  /^[A-Za-z0-9][A-Za-z0-9_.-]{0,90}\.(?:fbx|vrma)$/i.test(name) &&
  !name.includes("..");
export const handClipWeight = (weight, busy) => busy ? 0 : weight;

// A quintic envelope has zero velocity and acceleration at both ends.
export const easeMotion = t => {
  t = Math.max(0, Math.min(1, t));
  return t * t * t * (t * (t * 6 - 15) + 10);
};

export function createClipMotion() {
  const weights = { idle:0, walk:0, sit:0 };
  const armWeights = { idle:0, sit:0 };
  const times = { idle:0, walk:0, sit:0 };
  const velocities = { idle:0, walk:0, sit:0 };
  return {
    update(dt, { available = [], walk = 0, sit = 0, activity = "idle",
      quiet = false, reduced = false, resting = false, handsBusy = false } = {}) {
      dt = Number.isFinite(dt) ? Math.max(0, Math.min(dt, .05)) : 0;
      const enabled = new Set(available);
      // The sit clip is a held pose. Procedural sit/stand owns transitions.
      const target = {
        idle: enabled.has("idle") && sit < .05 && walk < .05 &&
          !quiet && !reduced && !resting ?
          (activity === "idle" ? .7 : activity === "listening" ||
            activity === "thinking" ? .35 : .45) : 0,
        walk: enabled.has("walk") && !reduced ? Math.min(1, walk) : 0,
        sit: enabled.has("sit") && sit > .98 && !reduced ? 1 : 0,
      };
      for (const key of CLIP_ACTIONS) {
        const rate = key === "sit" ? 18 : 22;
        const offset = weights[key] - target[key];
        const momentum = velocities[key] + rate * offset;
        const decay = Math.exp(-rate * dt);
        weights[key] = target[key] + (offset + momentum * dt) * decay;
        velocities[key] = (velocities[key] - rate * momentum * dt) * decay;
        if (Math.abs(weights[key] - target[key]) < .001 &&
            Math.abs(velocities[key]) < .01) {
          weights[key] = target[key]; velocities[key] = 0;
        }
        if (weights[key] > 0) times[key] += Math.max(0, dt);
        if (reduced) { weights[key] = 0; velocities[key] = 0; }
      }
      // A gesture or held prop immediately owns both arms. Once released,
      // blend arm motion back in independently of the torso clip so the hands
      // never jump to a later point in the loop.
      for (const key of ["idle", "sit"]) {
        if (handsBusy || reduced) armWeights[key] = 0;
        else armWeights[key] += Math.sign(weights[key] - armWeights[key]) *
          Math.min(Math.abs(weights[key] - armWeights[key]), Math.max(0, dt) / .45);
      }
      return { weights:{...weights}, armWeights:{...armWeights}, times:{...times} };
    },
    reset() {
      for (const key of CLIP_ACTIONS) {
        weights[key] = 0; times[key] = 0;
        velocities[key] = 0;
      }
      for (const key of ["idle", "sit"]) armWeights[key] = 0;
    },
  };
}

// Close imperfect loop endpoints without a single-frame pose discontinuity.
export function loopSample(seconds, duration) {
  if (!(duration > 0) || !Number.isFinite(seconds)) return { time:0, seam:0 };
  const time = ((seconds % duration) + duration) % duration;
  const window = Math.min(.18, duration * .12);
  return { time, seam:easeMotion((time - duration + window) / window) };
}
