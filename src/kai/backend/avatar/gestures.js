// gestures.js - what her hands do (2026-10-01): wave, point, thumbs up, clap,
// a heart, a shrug, a stretch, and picking something up, putting it down and
// drinking from it.
//
// Each gesture is a pose over time, blended in and out over her idle pose; the
// legs are body.js's and are left alone, so she can wave while she walks.
// Picking up brings a small side table with something on it; she reaches,
// closes her hand, lifts it and keeps holding it until she puts it down.
//
// The angles were measured on Manuka (VRM 0.x) in the browser, not derived:
// on her right arm +Z raises the upper arm and +Y swings it forward; the left
// arm is the mirror (x, -y, -z); a right finger curls toward the palm with -Z.
// A VRM 1.0 model faces the other way about Y, so its X and Z flip (`flip`).

import * as THREE from "three";

export const GESTURES = [
  "wave", "point", "clap", "heart", "shrug", "stretch", "pickup", "putdown", "drink", "feed", "hug",
];
export const LABELS = {
  wave: "Wave", point: "Point", clap: "Clap", heart: "Heart", shrug: "Shrug",
  stretch: "Stretch", pickup: "Pick up", putdown: "Put down", drink: "Drink",
  feed: "Feed Kai", hug: "Hug",
};

const IN = 0.35; // seconds to blend into a gesture
const OUT = 0.45; // and out of it
const FINGERS = ["Index", "Middle", "Ring", "Little"];
const JOINTS = ["Proximal", "Intermediate", "Distal"];
const THUMB = ["ThumbMetacarpal", "ThumbProximal", "ThumbDistal"];
const ARM = ["UpperArm", "LowerArm", "Hand"];
const PROPS = ["cup", "book", "flower", "apple"];

const smooth = (x) => { const t = Math.min(1, Math.max(0, x)); return t * t * (3 - 2 * t); };
const mix = (a, b, k) => a + (b - a) * k;

// Hug starts open, folds into a brief embrace, then opens again before the
// outer gesture blend returns her to idle. The return-to-open phase avoids a
// single held, clasped pose that reads as a static puppet gesture.
export function hugWrapAt(t) {
  return smooth(Math.min((t - 0.45) / 0.55, (2.35 - t) / 0.55));
}

// Poses are written for the right side; `side("left", ...)` mirrors them.
function pose() {
  return {};
}
function arm(p, side, upper, lower, hand = [0, 0, 0]) {
  const s = side === "left" ? -1 : 1;
  const m = (r) => [r[0], s * r[1], s * r[2]];
  p[side + "UpperArm"] = m(upper);
  p[side + "LowerArm"] = m(lower);
  p[side + "Hand"] = m(hand);
}
function fingers(p, side, curl, { index = curl, thumb = curl * 0.6 } = {}) {
  const s = side === "left" ? -1 : 1;
  for (const f of FINGERS) {
    const c = f === "Index" ? index : curl;
    for (const j of JOINTS) p[side + f + j] = [0, 0, -s * c];
  }
  for (const j of THUMB) p[side + j] = [0, -s * thumb * 0.5, -s * thumb * 0.4];
}

// The held pose: forearm up, the thing at her chest. Also where pickup ends,
// putdown and drink start, and what her right arm does while she walks.
function holding(p, kind = null) {
  if (kind === "cup") {
    arm(p, "right", [0, 0.42, -1.02], [0, 1.68, 0.18], [0, 0, 0]);
    fingers(p, "right", 0.62, { index: 0.48, thumb: 1.05 });
    return p;
  }
  arm(p, "right", [0, 0.42, -1.02], [0, 1.72, 0.18], [0, 0.0, 0.0]);
  fingers(p, "right", 0.95, { thumb: 0.7 });
  return p;
}
// Leaning, her knuckles land within about 2 cm of where the table puts the
// thing (searched over a grid on Manuka, 2026-10-01).
function reaching(p) {
  arm(p, "right", [0, 0.9, -0.4], [0, 0.6, 0], [0, 0, 0]);
  return p;
}

const DEFS = {
  wave: {
    seconds: 2.6,
    at(t, p) {
      arm(p, "right", [0, 0.35, -0.25], [0, 0, 1.75 + 0.32 * Math.sin(t * Math.PI * 2 * 2.1)]);
      fingers(p, "right", 0.08, { thumb: 0 });
    },
  },
  point: {
    seconds: 2.4,
    // Forward, a little out to her side and below her face: straight at the
    // camera, her hand covered her face (2026-10-01).
    at(t, p) {
      arm(p, "right", [0, 0.85, -0.12], [0, 0, 0.08]);
      fingers(p, "right", 1.45, { index: 0, thumb: 1.0 });
    },
  },
  clap: {
    seconds: 2.4,
    at(t, p) {
      const open = 0.5 + 0.5 * Math.cos(t * Math.PI * 2 * 2.4); // 1 apart, 0 together
      for (const side of ["right", "left"]) {
        arm(p, side, [0, 1.05, -0.78], [0, 1.35 + 0.3 * open, 0], [-1.3, 0, 0]);
        fingers(p, side, 0.1, { thumb: 0 });
      }
    },
  },
  heart: {
    seconds: 2.8,
    at(t, p) {
      for (const side of ["right", "left"]) {
        arm(p, side, [0, 0.75, -0.62], [0, 1.95, 0.2], [-0.6, 0, 0.3]);
        fingers(p, side, 0.75, { index: 0.95, thumb: 0.2 });
      }
    },
  },
  shrug: {
    seconds: 2.0,
    at(t, p, body) {
      for (const side of ["right", "left"]) {
        arm(p, side, [0, 0.28, -0.95], [0, 1.25, 0.1], [-1.4, 0, 0]);
        fingers(p, side, 0.1, { thumb: 0 });
      }
      body.shoulders = 0.12;
      body.headTilt = 0.12;
    },
  },
  stretch: {
    seconds: 3.0,
    at(t, p, body) {
      for (const side of ["right", "left"]) {
        arm(p, side, [0, 0.15, 1.35], [0, 0, 0.25]);
        fingers(p, side, 0.05, { thumb: 0 });
      }
      body.lean = -0.1;
    },
  },
  pickup: {
    seconds: 3.0,
    // 0 - 1.1 reach down to the table; 1.1 - 1.4 close the hand; then lift.
    at(t, p, body) {
      const reach = reaching({});
      fingers(reach, "right", 0.05, { thumb: 0 });
      const grip = reaching({});
      fingers(grip, "right", 0.95, { thumb: 0.7 });
      const held = holding({});
      if (t < 1.1) blendInto(p, reach, 1);
      else if (t < 1.4) blendInto(p, reach, 1), blendInto(p, grip, smooth((t - 1.1) / 0.3));
      else blendInto(p, grip, 1), blendInto(p, held, smooth((t - 1.4) / 1.1));
      body.lean = 0.42 * (t < 1.4 ? smooth(t / 0.8) : 1 - smooth((t - 1.4) / 1.0));
      body.grabAt = 1.25;
    },
  },
  putdown: {
    seconds: 2.6,
    at(t, p, body) {
      const held = holding({});
      const reach = reaching({});
      fingers(reach, "right", 0.95, { thumb: 0.7 });
      const open = reaching({});
      fingers(open, "right", 0.05, { thumb: 0 });
      if (t < 1.1) blendInto(p, held, 1), blendInto(p, reach, smooth(t / 1.1));
      else if (t < 1.4) blendInto(p, reach, 1), blendInto(p, open, smooth((t - 1.1) / 0.3));
      else blendInto(p, open, 1);
      body.lean = 0.42 * (t < 1.4 ? smooth(t / 0.8) : 1 - smooth((t - 1.4) / 0.9));
      body.releaseAt = 1.25;
    },
  },
  drink: {
    seconds: 3.0,
    at(t, p, body) {
      const held = holding({}, "cup");
      const sip = holding({}, "cup");
      arm(sip, "right", [0, 0.55, -0.62], [0, 2.3, 0.3], [0.35, 0, 0]);
      fingers(sip, "right", 0.62, { index: 0.48, thumb: 1.05 });
      const up = t < 1.0 ? smooth(t / 1.0) : t < 2.0 ? 1 : 1 - smooth((t - 2.0) / 1.0);
      blendInto(p, held, 1);
      blendInto(p, sip, up);
      body.headTilt = -0.18 * up;
    },
  },
  feed: {
    seconds: 2.9,
    at(t, p, body) {
      const held = holding({}, "apple");
      const eat = {};
      arm(eat, "right", [0, 0.58, -0.7], [0, 2.3, 0.34], [0.3, 0, 0]);
      fingers(eat, "right", 0.78, { thumb: 0.72 });
      const up = t < 0.8 ? smooth(t / 0.8) : t < 2.1 ? 1 : 1 - smooth((t - 2.1) / 0.8);
      blendInto(p, held, 1);
      blendInto(p, eat, up);
      body.headTilt = -0.08 * up;
      if (t >= 2.2) body.consumeAt = 2.2;
    },
  },
  hug: {
    seconds: 2.8,
    at(t, p, body) {
      const wrap = hugWrapAt(t);
      for (const side of ["right", "left"]) {
        // On Manuka, large inward forearm rotation meets both wrists at her
        // sternum and reads as a clasp. Reach forward with open palms instead.
        const upper = [0, mix(0.45, 1.1, wrap), mix(-0.55, 0.15, wrap)];
        const lower = [0, mix(0.2, 0.45, wrap), mix(0.1, -0.1, wrap)];
        arm(p, side, upper, lower, [mix(-0.4, -1.2, wrap), 0, mix(-0.1, 0.12, wrap)]);
        fingers(p, side, mix(0.08, 0.22, wrap), { thumb: mix(0, 0.35, wrap) });
      }
      body.shoulders = 0.05 * (1 - wrap);
      body.headTilt = -0.09 * wrap;
    },
  },
};

// p := p blended toward q by k (bones q has; p's missing bones start at q's).
function blendInto(p, q, k) {
  for (const [name, r] of Object.entries(q)) {
    const a = p[name] || r;
    p[name] = [mix(a[0], r[0], k), mix(a[1], r[1], k), mix(a[2], r[2], k)];
  }
}

// -- the things she picks up -----------------------------------------------------
function makeProp(kind) {
  const g = new THREE.Group();
  const mat = (color, rough = 0.6) => new THREE.MeshStandardMaterial({ color, roughness: rough });
  if (kind === "cup") {
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.03, 0.085, 24), mat("#f2efe9", 0.4));
    const coffee = new THREE.Mesh(new THREE.CircleGeometry(0.031, 24), mat("#5b3a24", 0.3));
    coffee.rotation.x = -Math.PI / 2;
    coffee.position.y = 0.036;
    const handle = new THREE.Mesh(new THREE.TorusGeometry(0.022, 0.006, 8, 16, Math.PI), mat("#f2efe9", 0.4));
    handle.position.x = 0.036;
    handle.rotation.z = -Math.PI / 2;
    g.add(body, coffee, handle);
  } else if (kind === "book") {
    const cover = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.03, 0.18), mat("#7a2f3f", 0.7));
    const pages = new THREE.Mesh(new THREE.BoxGeometry(0.122, 0.024, 0.172), mat("#f4ecd8", 0.9));
    pages.position.x = 0.006;
    g.add(cover, pages);
  } else if (kind === "flower") {
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.003, 0.003, 0.16, 8), mat("#4f8a3c"));
    const bloom = new THREE.Group();
    for (let i = 0; i < 6; i++) {
      const petal = new THREE.Mesh(new THREE.SphereGeometry(0.018, 12, 8), mat("#f28fb4", 0.5));
      petal.scale.set(1, 0.45, 0.7);
      petal.position.set(Math.cos((i / 6) * Math.PI * 2) * 0.02, 0, Math.sin((i / 6) * Math.PI * 2) * 0.02);
      bloom.add(petal);
    }
    const heart = new THREE.Mesh(new THREE.SphereGeometry(0.01, 10, 8), mat("#f7d35c", 0.5));
    bloom.add(heart);
    bloom.position.y = 0.085;
    g.add(stem, bloom);
  } else {
    const apple = new THREE.Mesh(new THREE.SphereGeometry(0.038, 20, 16), mat("#c8323a", 0.35));
    apple.scale.y = 0.92;
    const stalk = new THREE.Mesh(new THREE.CylinderGeometry(0.002, 0.002, 0.02, 6), mat("#5a3d22"));
    stalk.position.y = 0.04;
    g.add(apple, stalk);
  }
  g.userData.kind = kind;
  return g;
}

// How each thing stands on the table, and how far above the middle of her grip
// it sits once held (a flower is held by its stem, below the bloom).
const ON_TABLE_Y = { cup: 0.043, book: 0.015, flower: 0.08, apple: 0.035 };
const IN_GRIP_Y = { cup: 0, book: 0.01, flower: 0.02, apple: 0 };

export function createGestures({ avatar, flip }) {
  const g = {
    name: null, t: 0, def: null,
    rest: {}, // bone -> [x, y, z] as the idle pose left it, per model
    shoulders: {}, // shoulder -> its resting Z
    root: null,
    holding: null, // the prop in her hand, or null
    table: null, prop: null, tableFade: 0, tableWanted: 0,
    grabbed: false, released: false,
    next: 0, // which thing the next pickup brings
    queue: [], // gestures to run after this one: [name, kind]
    lastPose: {}, lastBody: { lean:0, shoulders:0, headTilt:0 },
    transition: null, transitionTime: 0, cupTilt: 0,
  };
  const v = new THREE.Vector3();

  function bone(name) {
    return avatar._bone(name);
  }

  function capture() {
    g.root = avatar.vrm?.scene || null;
    g.rest = {};
    for (const side of ["left", "right"]) {
      for (const part of [...ARM, ...THUMB, ...FINGERS.flatMap((f) => JOINTS.map((j) => f + j))]) {
        const b = bone(side + part);
        if (b) g.rest[side + part] = [b.rotation.x, b.rotation.y, b.rotation.z];
      }
    }
    g.shoulders = {};
    for (const name of ["rightShoulder", "leftShoulder"]) {
      const b = bone(name);
      if (b) g.shoulders[name] = b.rotation.z;
    }
    // A new model: anything she held stays behind.
    dropProp(true);
    g.name = g.def = null;
    g.queue = [];
    g.lastPose = {};
    g.lastBody = { lean:0, shoulders:0, headTilt:0 };
    g.transition = null;
    g.cupTilt = 0;
  }

  function beginTransition() {
    g.transition = { pose: g.lastPose, body: g.lastBody };
    g.transitionTime = 0;
  }

  function cancel() {
    beginTransition();
    g.name = g.def = null;
    g.queue = [];
    // A held prop remains in her grip when speech or motion is interrupted;
    // the hold pose eases in from the rendered action. A reach that has not
    // reached contact has no owner, so its table prop is removed.
    if (g.holding) {
      if (g.prop) { g.prop.removeFromParent(); g.prop = null; }
      g.tableFade = 0;
      if (g.table) g.table.visible = false;
    } else dropProp(true);
    g.tableWanted = 0;
  }

  // A drink needs a cup: one is picked up first, and anything else she holds
  // is put down before that - raised to her mouth, a book looked eaten.
  function play(name, kind = null) {
    if (!DEFS[name]) return false;
    if (avatar.vrm && avatar.vrm.scene !== g.root) capture();
    // Finish the contact phase before changing plans. Interrupting a reach
    // would leave its table and prop on stage with nobody responsible for them.
    if (g.name === "pickup" || g.name === "putdown") {
      const picking = g.name === "pickup";
      const heldKind = picking ? g.prop?.userData.kind : null;
      if (name === "drink" || name === "feed") {
        const needed = name === "drink" ? "cup" : "apple";
        g.queue = picking && heldKind === needed ? [[name]] :
          [...(picking ? [["putdown"]] : []), ["pickup", needed], [name]];
      } else if (name === "putdown") {
        g.queue = picking ? [["putdown"]] : [];
      } else {
        g.queue = [...(picking ? [["putdown"]] : []), [name, kind]];
      }
      return true;
    }
    g.queue = [];
    // A free-hand gesture must never borrow the arm that is gripping a prop.
    // Put it back first, including when a second pickup replaces the first.
    if (g.holding && !["putdown", "drink", "feed"].includes(name)) {
      g.queue.push(["putdown"], [name, kind]);
      next();
      return true;
    }
    if (name === "drink" && g.holding?.userData.kind !== "cup") {
      if (g.holding) g.queue.push(["putdown"]);
      g.queue.push(["pickup", "cup"], ["drink"]);
      next();
      return true;
    }
    if (name === "feed" && g.holding?.userData.kind !== "apple") {
      if (g.holding) g.queue.push(["putdown"]);
      g.queue.push(["pickup", "apple"], ["feed"]);
      next();
      return true;
    }
    start(name, kind);
    return true;
  }

  function next() {
    const step = g.queue.shift();
    if (step) start(step[0], step[1] || null);
  }

  function start(name, kind) {
    if (name === "putdown" && !g.holding) return next(); // nothing to put down
    beginTransition();
    g.name = name;
    g.def = DEFS[name];
    g.t = 0;
    g.grabbed = g.released = false;
    if (name === "pickup") {
      if (g.holding) dropProp(true); // a new thing replaces the old
      setTable(kind || PROPS[g.next++ % PROPS.length]);
    } else if (name === "putdown") {
      setTable(null);
    }
  }

  // Reloaded mid-hold: hold it again, without the pickup.
  function holdNow(kind = PROPS[0]) {
    if (!avatar.vrm) return;
    if (avatar.vrm.scene !== g.root) capture();
    dropProp(false);
    const prop = makeProp(kind);
    attach(prop);
  }

  // -- the table --------------------------------------------------------------------
  function ensureTable() {
    if (g.table) return g.table;
    const t = new THREE.Group();
    const wood = new THREE.MeshStandardMaterial({ color: "#c9a77c", roughness: 0.75, transparent: true, opacity: 0 });
    const top = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.17, 0.025, 32), wood);
    const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.025, 1, 12), wood);
    const foot = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.11, 0.02, 24), wood);
    t.add(top, leg, foot);
    t.userData = { top, leg, foot, wood };
    t.visible = false;
    avatar.scene.add(t);
    g.table = t;
    return t;
  }

  function setTable(kind) {
    const t = ensureTable();
    g.tableWanted = 1;
    if (kind) {
      if (g.prop) t.remove(g.prop);
      g.prop = makeProp(kind);
      t.add(g.prop);
    }
    placeTable();
  }

  // Beside her right hand and a little in front, at the height her hand can
  // reach when she leans, wherever she is standing and however she is turned.
  function placeTable() {
    const t = g.table;
    const hips = bone("hips");
    const rs = bone("rightUpperArm");
    const ls = bone("leftUpperArm");
    if (!t || !hips || !rs || !ls) return;
    const rightPos = avatar.vrm.humanoid.getRawBoneNode("rightUpperArm").getWorldPosition(new THREE.Vector3());
    const leftPos = avatar.vrm.humanoid.getRawBoneNode("leftUpperArm").getWorldPosition(new THREE.Vector3());
    const right = rightPos.sub(leftPos).setY(0).normalize();
    const forward = new THREE.Vector3(0, 1, 0).cross(right);
    avatar.vrm.humanoid.getRawBoneNode("hips").getWorldPosition(v);
    const height = Math.max(0.45, v.y - 0.06);
    const at = v.clone().addScaledVector(right, 0.2).addScaledVector(forward, 0.3);
    t.position.set(at.x, 0, at.z);
    const { top, leg, foot } = t.userData;
    top.position.y = height;
    leg.scale.y = height;
    leg.position.y = height / 2;
    foot.position.y = 0.01;
    if (g.prop && g.prop.parent === t) g.prop.position.set(0, height + 0.0125 + ON_TABLE_Y[g.prop.userData.kind], 0);
  }

  function attach(prop) {
    const hand = avatar.vrm?.humanoid?.getRawBoneNode("rightHand");
    if (!hand) return;
    prop.removeFromParent();
    hand.add(prop);
    g.holding = prop;
    placeHeld();
  }

  // In the middle of her grip - between the wrist, the knuckles and the thumb
  // - and upright, every frame. A fixed offset in the hand bone's space put the
  // cup behind her hand on Manuka (the bone axes are the model's own), and a
  // cup held at her wrist's angle would tip.
  const grip = new THREE.Vector3();
  const knuckle = new THREE.Vector3();
  const thumbAt = new THREE.Vector3();
  const handQ = new THREE.Quaternion();
  const facing = new THREE.Quaternion();
  function placeHeld(dt = 0) {
    const prop = g.holding;
    const humanoid = avatar.vrm?.humanoid;
    const hand = humanoid?.getRawBoneNode("rightHand");
    const mid = humanoid?.getRawBoneNode("rightMiddleProximal");
    const thumb = humanoid?.getRawBoneNode("rightThumbProximal");
    if (!prop || !hand || !mid || !thumb) return;
    hand.getWorldPosition(grip);
    mid.getWorldPosition(knuckle);
    thumb.getWorldPosition(thumbAt);
    grip.add(knuckle).add(thumbAt).multiplyScalar(1 / 3);
    grip.y += IN_GRIP_Y[prop.userData.kind] || 0;
    // Upright, and turned with her.
    g.root.getWorldQuaternion(facing);
    hand.getWorldQuaternion(handQ).invert();
    prop.quaternion.copy(handQ.multiply(facing));
    // A drink should tilt a little as it reaches her lips and settle level as
    // she lowers it, instead of hovering at her mouth like a rigid prop.
    if (prop.userData.kind === "cup") {
      const sip = g.name === "drink" ? smooth(Math.min((g.t - 0.7) / 0.35, (2.35 - g.t) / 0.35)) : 0;
      g.cupTilt = mix(g.cupTilt, -0.22 * sip, 1 - Math.exp(-12 * dt));
      prop.rotateX(g.cupTilt);
    }
    prop.position.copy(hand.worldToLocal(grip));
  }

  function release() {
    const prop = g.holding;
    g.holding = null;
    if (!prop) return;
    ensureTable();
    placeTable();
    prop.removeFromParent();
    prop.rotation.set(0, 0, 0);
    g.prop = prop;
    g.table.add(prop);
    placeTable();
  }

  function consume() {
    const prop = g.holding;
    g.holding = null;
    if (!prop) return;
    prop.traverse((child) => {
      if (!child.isMesh) return;
      child.geometry.dispose();
      const materials = Array.isArray(child.material) ? child.material : [child.material];
      materials.forEach((material) => material.dispose());
    });
    prop.removeFromParent();
    g.tableWanted = 0;
  }

  function dropProp(now) {
    if (g.holding) { g.holding.removeFromParent(); g.holding = null; }
    if (now && g.table) {
      if (g.prop) { g.prop.removeFromParent(); g.prop = null; }
      g.tableWanted = 0;
      g.tableFade = 0;
      g.table.visible = false;
    }
  }

  // -- every frame ----------------------------------------------------------------
  function update(dt, walking, ambientHand = { left:0, right:0 }) {
    dt = Math.max(0, Math.min(dt, 0.05)); // a resumed tab must not skip contact phases
    const vrm = avatar.vrm;
    if (!vrm) return;
    if (vrm.scene !== g.root) capture();
    const f = flip();
    const body = { lean: 0, shoulders: 0, headTilt: 0, grabAt: null, releaseAt: null };
    const target = {};
    let k = 0;

    if (g.holding) holding(target, g.holding.userData.kind);
    if (g.def) {
      g.t += dt;
      const p = {};
      g.def.at(g.t, p, body);
      const end = g.def.seconds;
      // Pickup, putdown and drink start or end in the held pose, so only the
      // ends that meet her idle pose are blended.
      const inK = g.name === "putdown" || g.name === "drink" ? 1 : smooth(g.t / IN);
      const outK = g.name === "pickup" || g.name === "drink" ? 1 : smooth((end - g.t) / OUT);
      k = Math.min(inK, outK);
      blendInto(target, p, 1);
      if (body.grabAt !== null && !g.grabbed && g.t >= body.grabAt && g.prop) {
        g.grabbed = true;
        attach(g.prop);
        g.prop = null;
        g.tableWanted = 0;
      }
      if (body.releaseAt !== null && !g.released && g.t >= body.releaseAt) {
        g.released = true;
        release();
      }
      if (body.consumeAt !== undefined && !g.released && g.t >= body.consumeAt) {
        g.released = true;
        consume();
      }
      if (g.t >= end) {
        if (g.name === "putdown") g.tableWanted = 0;
        g.name = g.def = null;
        next();
      }
    }
    if (g.holding && !g.def) k = 1;

    // Arms and fingers: rest, blended toward the target by k. A bone the
    // target does not name is at rest (and body.js's walking swing, which
    // sets the upper arms' X, survives on the side not being used).
    g.transitionTime += dt;
    const transitionK = smooth(g.transitionTime / 0.35);
    const rendered = {};
    for (const [name, rest] of Object.entries(g.rest)) {
      const b = bone(name);
      if (!b) continue;
      const want = target[name];
      if (!want && !g.transition) {
        if (b.userData.kaiGesture) {
          b.rotation.y = rest[1];
          b.rotation.z = rest[2];
          if (!name.endsWith("UpperArm")) b.rotation.x = rest[0];
          b.userData.kaiGesture = false;
        }
        const side = name.startsWith("left") ? "left" : "right";
        const amount = !walking && !g.def && !g.holding
          ? Math.max(0, Math.min(1, ambientHand?.[side] || 0)) : 0;
        if (name.endsWith("Hand")) {
          const mirror = side === "left" ? -1 : 1;
          b.rotation.y += flip() * mirror * 0.08 * amount;
        } else if (/(?:Index|Middle|Ring|Little)Proximal$/.test(name)) {
          const mirror = side === "left" ? -1 : 1;
          b.rotation.set(rest[0], rest[1], rest[2] + flip() * mirror * 0.045 * amount);
        }
        // Leave idle clip tracks intact when this layer does not own the bone.
        rendered[name] = [b.rotation.x, b.rotation.y, b.rotation.z];
        continue;
      }
      const baseX = name.endsWith("UpperArm") ? b.rotation.x : rest[0];
      const desired = want ? [mix(baseX, -f * want[0], k),
        mix(rest[1], want[1], k), mix(rest[2], -f * want[2], k)] : [baseX, rest[1], rest[2]];
      const from = g.transition?.pose[name];
      const angles = from ? desired.map((value, i) => mix(from[i], value, transitionK)) : desired;
      b.rotation.set(...angles);
      b.userData.kaiGesture = k > 0 || !!g.transition;
      rendered[name] = angles;
    }
    g.lastPose = rendered;
    for (const key of ["lean", "headTilt", "shoulders"]) {
      const desired = (body[key] || 0) * k;
      body[key] = g.transition ? mix(g.transition.body[key], desired, transitionK) : desired;
    }
    g.lastBody = { lean:body.lean, headTilt:body.headTilt, shoulders:body.shoulders };
    if (transitionK >= 1) g.transition = null;

    // The rest of her joins in: a lean to reach, shoulders up for a shrug.
    // Forward is +X times `flip`, as for the pat's head dip in body.js.
    if (body.lean) {
      for (const [name, share] of [["spine", 0.5], ["chest", 0.35], ["upperChest", 0.15]]) {
        const b = bone(name);
        if (b) b.rotation.x += f * body.lean * share;
      }
    }
    if (body.headTilt) {
      const head = bone("head");
      if (head) head.rotation.x += f * body.headTilt;
    }
    // Set, not added to: nothing else resets the shoulders each frame, so an
    // addition piled up until a shrug became arms over her head (seen
    // 2026-10-01). The spine and head above are reset by the idle pose.
    for (const [name, sign] of [["rightShoulder", 1], ["leftShoulder", -1]]) {
      const b = bone(name);
      const rest = g.shoulders[name];
      if (b && rest !== undefined) b.rotation.z = rest + sign * -f * body.shoulders;
    }

    if (g.holding) placeHeld(dt);

    // The table fades in for a pickup and out once it is empty.
    if (g.table) {
      g.tableFade = mix(g.tableFade, g.tableWanted, 1 - Math.exp(-6 * dt));
      const op = g.tableFade < 0.01 && !g.tableWanted ? 0 : g.tableFade;
      g.table.visible = op > 0.01;
      const wood = g.table.userData.wood;
      wood.opacity = op;
      wood.transparent = op < 0.99;
      if (!g.table.visible && g.prop && !g.def) { g.prop.removeFromParent(); g.prop = null; }
    }
  }

  return {
    play, update, holdNow, cancel,
    get playing() { return g.name; },
    get holding() { return g.holding?.userData.kind || null; },
  };
}
