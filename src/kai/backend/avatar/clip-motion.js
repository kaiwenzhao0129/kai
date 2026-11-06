// Small clip envelope shared by body.js. The avatar's procedural pose remains
// the base each frame; sampled clip quaternions are blended onto selected bones.
export const CLIP_ACTIONS = ["idle", "walk", "sit"];
export const validClipFile = (name) => typeof name === "string" &&
  /^[A-Za-z0-9][A-Za-z0-9_.-]{0,90}\.(?:fbx|vrma)$/i.test(name) &&
  !name.includes("..");
export const handClipWeight = (weight, busy) => busy ? 0 : weight;
// Root travel owns walk phase. Match its cadence to the loaded in-place clip
// so the feet, body bob and sampled pose do not run on separate clocks.
export const walkStrideRate = (duration, fallback) =>
  Number.isFinite(duration) && duration > 0 ? 1 / duration : fallback;
export const walkClipTime = (phase, duration) =>
  Number.isFinite(duration) && duration > 0 ?
    (((phase / (Math.PI * 2)) % 1 + 1) % 1) * duration : 0;

export function createClipMotion() {
  const weights = { idle:0, walk:0, sit:0 };
  const armWeights = { idle:0, sit:0 };
  const times = { idle:0, walk:0, sit:0 };
  return {
    update(dt, { available = [], walk = 0, sit = 0, activity = "idle",
      quiet = false, reduced = false, resting = false, handsBusy = false } = {}) {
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
        const step = Math.max(0, dt) / (key === "sit" ? .45 : .32);
        weights[key] += Math.sign(target[key] - weights[key]) *
          Math.min(Math.abs(target[key] - weights[key]), step);
        if (weights[key] > 0) times[key] += Math.max(0, dt);
        if (reduced) weights[key] = 0;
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
      for (const key of CLIP_ACTIONS) { weights[key] = 0; times[key] = 0; }
      for (const key of ["idle", "sit"]) armWeights[key] = 0;
    },
  };
}
