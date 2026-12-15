export function listeningCue() {
  const LISTEN_DELAY = 0.45, NOD_DURATION = 0.36, COOLDOWN = 5, ABORT_RATE = 1 / 0.12;
  let listenTime = 0, nodTime = 0, cooldown = 0, value = 0;
  let nodActive = false, turnUsed = false;

  return (activity, dt, enabled) => {
    const step = Number.isFinite(dt) && dt > 0 ? dt : 0;
    cooldown = Math.max(0, cooldown - step);
    if (!enabled || step > .25) {
      listenTime = nodTime = value = 0;
      nodActive = false; turnUsed = activity === "listening";
      return 0;
    }
    if (activity === "listening") {
      listenTime += step;
      if (listenTime >= LISTEN_DELAY && cooldown > 0) turnUsed = true;
      if (!turnUsed && !nodActive && cooldown <= 0 && listenTime >= LISTEN_DELAY) {
        nodActive = turnUsed = true;
        nodTime = Math.min(listenTime - LISTEN_DELAY, 0.1);
        cooldown = COOLDOWN;
      } else if (nodActive) {
        nodTime += step;
      }
    } else {
      listenTime = 0;
      turnUsed = false;
      nodActive = false;
    }
    if (nodActive && nodTime < NOD_DURATION) {
      const s = Math.sin((Math.PI * nodTime) / NOD_DURATION);
      value = s * s;
    } else if (nodActive) {
      nodActive = false;
      value = 0;
    } else if (value > 0) {
      value = Math.max(0, value - step * ABORT_RATE);
    }
    return Math.min(1, Math.max(0, value));
  };
}

// Advance on the avatar clock only. No queued callbacks survive a turn.
export function turnCues() {
  const nod = listeningCue();
  let previous = "", age = 0, glanceWait = 0, returnWait = 0;
  let glance = false, returning = false, armed = false;
  const ease = t => (1 - Math.cos(Math.PI * Math.max(0, Math.min(1,t)))) / 2;
  return (activity, elapsed, enabled, directed) => {
    const dt = Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : 0;
    const active = enabled && dt <= .25;
    const changed = previous !== activity;
    age = changed ? dt : age + dt;
    glanceWait = Math.max(0, glanceWait - dt);
    returnWait = Math.max(0, returnWait - dt);
    if (changed) {
      returning = activity === "idle" && previous === "speaking" && armed && !returnWait;
      glance = activity === "thinking" && !glanceWait;
      armed = false;
    }
    previous = activity;
    if (!active || directed) {
      glance = returning = armed = false;
    } else if (activity === "speaking" && age >= .9) {
      armed = true;
    }
    const look = glance ? ease((age-.35)/.16) * ease((1.47-age)/.24) : 0;
    const settle = returning ? ease((age-.18)/.35) * ease((1.25-age)/.45) : 0;
    if (look && !glanceWait) glanceWait = 4;
    if (settle && !returnWait) returnWait = 4.5;
    return {dip:nod(activity,dt,active),look,settle};
  };
}
