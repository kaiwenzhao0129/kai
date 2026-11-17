// Small clip envelope shared by body.js. The avatar's procedural pose remains
// the base each frame; sampled clip quaternions are blended onto selected bones.
// Refined to support separate start_walk, walk, stop_walk, sit_down, sit, stand_up actions.

export const CLIP_ACTIONS = [
  "idle",
  "start_walk",
  "walk",
  "stop_walk",
  "sit_down",
  "sit",
  "stand_up",
];

export const ACTION_ALIASES = {
  walk_start: "start_walk",
  walk_loop: "walk",
  walk_stop: "stop_walk",
  sit_start: "sit_down",
  seated_idle: "sit",
  sit_idle: "sit",
  stand_start: "stand_up",
};

export const validClipFile = (name) =>
  typeof name === "string" &&
  /^[A-Za-z0-9][A-Za-z0-9_.-]{0,90}\.(?:fbx|vrma|glb|gltf)$/i.test(name) &&
  !name.includes("..");

export const handClipWeight = (weight, busy) => (busy ? 0 : weight);

export function createClipMotion() {
  const weights = {};
  const armWeights = {};
  const times = {};
  for (const key of CLIP_ACTIONS) {
    weights[key] = 0;
    armWeights[key] = 0;
    times[key] = 0;
  }

  // Active state tracker for transitions
  let activeTransition = null; // { name: "start_walk" | "stop_walk" | "sit_down" | "stand_up", elapsed: 0, duration: 0.5 }
  let prevWalk = 0;
  let prevSitTarget = 0;

  return {
    update(
      dt,
      {
        available = [],
        durations = {},
        walk = 0,
        sit = 0,
        activity = "idle",
        quiet = false,
        reduced = false,
        resting = false,
        handsBusy = false,
        walkTimeDelta = undefined,
        speed = 1.0,
        paused = false,
      } = {},
    ) {
      const effectiveDt = paused ? 0 : Math.max(0, dt) * Math.max(0.01, speed);
      const enabled = new Set(
        available.map((a) => ACTION_ALIASES[a] || a),
      );

      // Detect intent changes for transitions
      const walkingNow = walk > 0.05;
      const wasWalking = prevWalk > 0.05;
      prevWalk = walk;

      const sitRequested = sit > 0.05;
      const wasSitRequested = prevSitTarget > 0.05;
      prevSitTarget = sit;

      // Check transition starts
      if (walkingNow && !wasWalking && enabled.has("start_walk") && !reduced) {
        activeTransition = {
          name: "start_walk",
          elapsed: 0,
          duration: durations.start_walk || 0.5,
        };
        times.start_walk = 0;
      } else if (!walkingNow && wasWalking && enabled.has("stop_walk") && !reduced && sit < 0.05) {
        activeTransition = {
          name: "stop_walk",
          elapsed: 0,
          duration: durations.stop_walk || 0.45,
        };
        times.stop_walk = 0;
      } else if (sitRequested && !wasSitRequested && enabled.has("sit_down") && !reduced) {
        activeTransition = {
          name: "sit_down",
          elapsed: 0,
          duration: durations.sit_down || 1.4,
        };
        times.sit_down = 0;
      } else if (!sitRequested && wasSitRequested && enabled.has("stand_up") && !reduced) {
        activeTransition = {
          name: "stand_up",
          elapsed: 0,
          duration: durations.stand_up || 1.2,
        };
        times.stand_up = 0;
      }

      // Advance active transition
      if (activeTransition) {
        activeTransition.elapsed += effectiveDt;
        times[activeTransition.name] = activeTransition.elapsed;
        // Check for interruption or completion
        if (
          (activeTransition.name === "start_walk" && !walkingNow) ||
          (activeTransition.name === "stop_walk" && walkingNow) ||
          (activeTransition.name === "sit_down" && !sitRequested) ||
          (activeTransition.name === "stand_up" && sitRequested)
        ) {
          activeTransition = null; // interrupted
        } else if (activeTransition.elapsed >= activeTransition.duration) {
          activeTransition = null; // completed
        }
      }

      // Compute target weights
      const target = {
        idle: 0,
        start_walk: 0,
        walk: 0,
        stop_walk: 0,
        sit_down: 0,
        sit: 0,
        stand_up: 0,
      };

      if (reduced) {
        // Reduced motion: procedural only, zero clip weights
      } else if (activeTransition) {
        target[activeTransition.name] = 1.0;
      } else {
        target.walk = enabled.has("walk") ? Math.min(1, walk) : 0;
        target.sit = enabled.has("sit") && sit > 0.98 ? 1.0 : 0;
        target.idle =
          enabled.has("idle") && sit < 0.05 && walk < 0.05 && !quiet && !resting
            ? activity === "idle"
              ? 0.7
              : activity === "listening" || activity === "thinking"
                ? 0.35
                : 0.45
            : 0;
      }

      // Blend weights towards targets
      for (const key of CLIP_ACTIONS) {
        const easeTime =
          key === "sit"
            ? 0.45
            : key === "start_walk" || key === "stop_walk"
              ? 0.22
              : 0.32;
        const step = effectiveDt / easeTime;
        weights[key] +=
          Math.sign(target[key] - weights[key]) *
          Math.min(Math.abs(target[key] - weights[key]), step);

        if (reduced) {
          weights[key] = 0;
        } else if (weights[key] > 0) {
          if (key === "walk" && walkTimeDelta !== undefined) {
            times.walk += walkTimeDelta;
          } else if (!activeTransition || activeTransition.name !== key) {
            times[key] += effectiveDt;
          }
        }
      }

      // Arm weights: immediate zero on gesture/prop ownership, then ease back
      const armKeys = ["idle", "walk", "sit", "sit_down", "stand_up"];
      for (const key of armKeys) {
        if (handsBusy || reduced) {
          armWeights[key] = 0;
        } else {
          const armStep = effectiveDt / 0.45;
          armWeights[key] +=
            Math.sign(weights[key] - armWeights[key]) *
            Math.min(Math.abs(weights[key] - armWeights[key]), armStep);
        }
      }

      const hasTransitions = available.some((a) =>
        [
          "start_walk",
          "stop_walk",
          "sit_down",
          "stand_up",
          "walk_start",
          "walk_stop",
          "sit_start",
          "stand_start",
        ].includes(a),
      );

      const outWeights = hasTransitions
        ? { ...weights }
        : { idle: weights.idle, walk: weights.walk, sit: weights.sit };
      const outArmWeights = hasTransitions
        ? { ...armWeights }
        : { idle: armWeights.idle, sit: armWeights.sit };
      const outTimes = hasTransitions
        ? { ...times }
        : { idle: times.idle, walk: times.walk, sit: times.sit };

      return {
        weights: outWeights,
        armWeights: outArmWeights,
        times: outTimes,
        activeTransition: activeTransition?.name || null,
      };
    },

    reset() {
      for (const key of CLIP_ACTIONS) {
        weights[key] = 0;
        armWeights[key] = 0;
        times[key] = 0;
      }
      activeTransition = null;
      prevWalk = 0;
      prevSitTarget = 0;
    },

    scrub(action, time) {
      if (times[action] !== undefined) {
        times[action] = Math.max(0, time);
      }
    },
  };
}
