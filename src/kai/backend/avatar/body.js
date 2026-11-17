// body.js - what her body does besides stand there (Phase 6, track 3).
//
//   touch   a raycast from the pointer against a sphere around her head. A
//           click that lands is a pat: she smiles at once, hearts rise, and
//           POST /device/touch tells Kai it happened - no words involved.
//   hands   wave, point, thumbs up, clap, heart, shrug, stretch, pick up, put
//           down, drink, feed and hug - gestures.js, asked like a motion.
//   motion  walk, sit, stand, come closer, step back. Asked for by a movement
//           marker in a reply (<walk>, <sit>), which reaches the page as the
//           device state's `motion` + `moved`, or by the Move row in the
//           wardrobe panel (PUT /device/motion).
//   clips   an animation file per motion, if the owner has put any in
//           ~/kai/avatar/clips with an index.json: Mixamo .fbx (retargeted) or
//           .vrma. Idle, walk and seated idle sample selected normalized bones
//           over the procedural base; hands/props and travel remain independent.
//           Without one the motion is procedural - legs and arms swung
//           from a phase, hips lowered onto a stool - so it works with no
//           assets at all.
//
// Everything here runs from Avatar.animate() just before vrm.update(), so it
// adds to the idle pose the avatar has already set this frame.

import * as THREE from "three";
import { createGestures, GESTURES, LABELS } from "./gestures.js";
import { CLIP_ACTIONS, ACTION_ALIASES, createClipMotion, handClipWeight, validClipFile } from "./clip-motion.js";

const SPEED = 0.42; // metres a second, a stroll
const STRIDES = 1.85; // strides a second while walking
const SWING = 0.42; // how far a thigh swings, radians
const SIT_BEND = 1.45; // thigh forward and shin back when seated, radians
const PAT_SECONDS = 1.3;
const HEAD_RADIUS = 0.13;
const CLIPS_URL = "/avatar/clips/";
const ACTIONS = [
  "walk",
  "sit",
  "stand",
  "start_walk",
  "stop_walk",
  "sit_down",
  "stand_up",
  "closer",
  "back",
];

const BODY_ALL_BONES = new Set([
  "spine", "chest", "upperChest",
  "leftUpperLeg", "leftLowerLeg", "leftFoot", "leftToes",
  "rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes",
  "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
  "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand",
]);

const CLIP_BONES = {
  idle: new Set([
    "spine", "chest", "upperChest",
    "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
    "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand",
  ]),
  start_walk: BODY_ALL_BONES,
  walk: BODY_ALL_BONES,
  stop_walk: BODY_ALL_BONES,
  sit_down: BODY_ALL_BONES,
  sit: BODY_ALL_BONES,
  stand_up: BODY_ALL_BONES,
};

const ARM_BONES = new Set([
  "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
  "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand",
]);

const STYLES = `
.kai-hud .moves{display:grid;grid-template-columns:repeat(5,1fr);gap:6px}
.kai-hud .moves button{padding:5px 2px;cursor:pointer;font:inherit;font-size:11px;color:inherit;
  background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:8px}
.kai-hud .moves button:hover{background:rgba(255,255,255,.1)}
`;

// Universal bone name mapping supporting Mixamo, VRM humanoid canonical, and Blender conventions
const BONE_ALIASES = {
  // Mixamo
  mixamorigHips: "hips", mixamorigSpine: "spine", mixamorigSpine1: "chest", mixamorigSpine2: "upperChest",
  mixamorigNeck: "neck", mixamorigHead: "head",
  mixamorigLeftShoulder: "leftShoulder", mixamorigLeftArm: "leftUpperArm", mixamorigLeftForeArm: "leftLowerArm",
  mixamorigLeftHand: "leftHand", mixamorigRightShoulder: "rightShoulder", mixamorigRightArm: "rightUpperArm",
  mixamorigRightForeArm: "rightLowerArm", mixamorigRightHand: "rightHand",
  mixamorigLeftUpLeg: "leftUpperLeg", mixamorigLeftLeg: "leftLowerLeg", mixamorigLeftFoot: "leftFoot",
  mixamorigLeftToeBase: "leftToes", mixamorigRightUpLeg: "rightUpperLeg", mixamorigRightLeg: "rightLowerLeg",
  mixamorigRightFoot: "rightFoot", mixamorigRightToeBase: "rightToes",
  // Blender / VRM canonical / Humanoid variations
  hips: "hips", root: "hips",
  spine: "spine", spine1: "chest", spine2: "upperChest", chest: "chest", upperchest: "upperChest",
  neck: "neck", head: "head",
  leftshoulder: "leftShoulder", leftarm: "leftUpperArm", leftforearm: "leftLowerArm", lefthand: "leftHand",
  rightshoulder: "rightShoulder", rightarm: "rightUpperArm", rightforearm: "rightLowerArm", righthand: "rightHand",
  leftupperarm: "leftUpperArm", leftlowerarm: "leftLowerArm", rightupperarm: "rightUpperArm", rightlowerarm: "rightLowerArm",
  leftupleg: "leftUpperLeg", leftupperleg: "leftUpperLeg", leftleg: "leftLowerLeg", leftlowerleg: "leftLowerLeg",
  leftfoot: "leftFoot", lefttoebase: "leftToes", lefttoes: "leftToes",
  rightupleg: "rightUpperLeg", rightupperleg: "rightUpperLeg", rightleg: "rightLowerLeg", rightlowerleg: "rightLowerLeg",
  rightfoot: "rightFoot", righttoebase: "rightToes", righttoes: "rightToes",
  // Common Blender _L / _R and .L / .R naming
  shoulder_l: "leftShoulder", "shoulder.l": "leftShoulder",
  upperarm_l: "leftUpperArm", "upperarm.l": "leftUpperArm", "upper_arm.l": "leftUpperArm",
  lowerarm_l: "leftLowerArm", "lowerarm.l": "leftLowerArm", "lower_arm.l": "leftLowerArm",
  hand_l: "leftHand", "hand.l": "leftHand",
  upperleg_l: "leftUpperLeg", "upperleg.l": "leftUpperLeg", "upper_leg.l": "leftUpperLeg",
  lowerleg_l: "leftLowerLeg", "lowerleg.l": "leftLowerLeg", "lower_leg.l": "leftLowerLeg",
  foot_l: "leftFoot", "foot.l": "leftFoot",
  toes_l: "leftToes", "toes.l": "leftToes",
  shoulder_r: "rightShoulder", "shoulder.r": "rightShoulder",
  upperarm_r: "rightUpperArm", "upperarm.r": "rightUpperArm", "upper_arm.r": "rightUpperArm",
  lowerarm_r: "rightLowerArm", "lowerarm.r": "rightLowerArm", "lower_arm.r": "rightLowerArm",
  hand_r: "rightHand", "hand.r": "rightHand",
  upperleg_r: "rightUpperLeg", "upperleg.r": "rightUpperLeg", "upper_leg.r": "rightUpperLeg",
  lowerleg_r: "rightLowerLeg", "lowerleg.r": "rightLowerLeg", "lower_leg.r": "rightLowerLeg",
  foot_r: "rightFoot", "foot.r": "rightFoot",
  toes_r: "rightToes", "toes.r": "rightToes",
};

function resolveVrmBone(rigName, vrm, avatar) {
  const normKey = rigName.replace(/[: -]/g, "").toLowerCase();
  const mapped = BONE_ALIASES[rigName] || BONE_ALIASES[normKey];
  if (mapped) {
    const node = vrm.humanoid?.getNormalizedBoneNode(mapped) || avatar._bone(mapped);
    if (node) return { vrmName: mapped, node };
  }
  const direct = avatar._bone(rigName);
  if (direct) return { vrmName: rigName, node: direct };
  return null;
}

function extractPelvisYTrack(track) {
  if (!track.values || track.values.length < 3) return null;
  const initialY = track.values[1];
  const times = track.times;
  const yDeltas = new Float32Array(times.length);
  for (let i = 0; i < times.length; i++) {
    yDeltas[i] = track.values[i * 3 + 1] - initialY;
  }
  return {
    times,
    values: yDeltas,
    initialY,
    sample(time) {
      if (times.length <= 1) return yDeltas[0] || 0;
      const maxT = times[times.length - 1];
      const t = maxT > 0 ? time % maxT : 0;
      let idx = 0;
      while (idx < times.length - 1 && times[idx + 1] <= t) idx++;
      if (idx >= times.length - 1) return yDeltas[times.length - 1];
      const t0 = times[idx], t1 = times[idx + 1];
      const frac = (t - t0) / Math.max(1e-5, t1 - t0);
      return yDeltas[idx] * (1 - frac) + yDeltas[idx + 1] * frac;
    },
  };
}

const lerpTo = (current, target, response, dt) => current + (target - current) * (1 - Math.exp(-response * dt));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function heartTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#ff7aa8";
  ctx.beginPath();
  ctx.moveTo(32, 54);
  ctx.bezierCurveTo(4, 34, 10, 10, 32, 24);
  ctx.bezierCurveTo(54, 10, 60, 34, 32, 54);
  ctx.fill();
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// A Mixamo clip, rewritten onto this VRM's normalized bones.
// Hips vertical translation (Y) is preserved for vertical dynamics; horizontal travel is discarded.
async function loadMixamo(url, vrm, avatar) {
  const { FBXLoader } = await import("three/addons/loaders/FBXLoader.js");
  const asset = await new FBXLoader().loadAsync(url);
  const clip = THREE.AnimationClip.findByName(asset.animations, "mixamo.com") || asset.animations[0];
  if (!clip) throw new Error("no animation in " + url);
  const restInverse = new THREE.Quaternion();
  const parentRest = new THREE.Quaternion();
  const q = new THREE.Quaternion();
  const old = vrm.meta?.metaVersion === "0";
  const tracks = [];
  let pelvisTrack = null;
  for (const track of clip.tracks) {
    const [rigName, property] = track.name.split(".");
    const resolved = resolveVrmBone(rigName, vrm, avatar);
    if (!resolved) continue;
    const { vrmName, node } = resolved;
    if (property === "position" && (vrmName === "hips" || rigName.toLowerCase().includes("hips"))) {
      pelvisTrack = extractPelvisYTrack(track);
      continue;
    }
    const rigNode = asset.getObjectByName(rigName);
    if (!node || !rigNode || !(track instanceof THREE.QuaternionKeyframeTrack)) continue;
    rigNode.getWorldQuaternion(restInverse).invert();
    rigNode.parent.getWorldQuaternion(parentRest);
    const values = track.values.slice();
    for (let i = 0; i < values.length; i += 4) {
      q.fromArray(values, i).premultiply(parentRest).multiply(restInverse).toArray(values, i);
    }
    tracks.push(new THREE.QuaternionKeyframeTrack(
      `${node.name}.${property}`,
      track.times,
      old ? values.map((v, i) => (i % 2 === 0 ? -v : v)) : values,
    ));
  }
  const animClip = new THREE.AnimationClip(url, clip.duration, tracks);
  if (pelvisTrack) animClip.pelvisTrack = pelvisTrack;
  return animClip;
}

async function loadVrma(url, vrm) {
  const { GLTFLoader } = await import("three/addons/loaders/GLTFLoader.js");
  const { VRMAnimationLoaderPlugin, createVRMAnimationClip } = await import("@pixiv/three-vrm-animation");
  const loader = new GLTFLoader();
  loader.register((parser) => new VRMAnimationLoaderPlugin(parser));
  const gltf = await loader.loadAsync(url);
  const animation = gltf.userData.vrmAnimations?.[0];
  if (!animation) throw new Error("no VRM animation in " + url);
  const clip = createVRMAnimationClip(animation, vrm);
  let pelvisTrack = null;
  const posTrack = clip.tracks.find((t) => t.name.includes("hips") && t.name.endsWith(".position"));
  if (posTrack) {
    pelvisTrack = extractPelvisYTrack(posTrack);
  }
  // Drop position tracks from bone playback; pelvisTrack preserves vertical Y motion
  clip.tracks = clip.tracks.filter((track) => !track.name.endsWith(".position"));
  if (pelvisTrack) clip.pelvisTrack = pelvisTrack;
  return clip;
}

async function loadGltfClip(url, vrm, avatar) {
  const { GLTFLoader } = await import("three/addons/loaders/GLTFLoader.js");
  const loader = new GLTFLoader();
  const gltf = await loader.loadAsync(url);
  if (gltf.userData?.vrmAnimations?.length) {
    const { createVRMAnimationClip } = await import("@pixiv/three-vrm-animation");
    const clip = createVRMAnimationClip(gltf.userData.vrmAnimations[0], vrm);
    let pelvisTrack = null;
    const posTrack = clip.tracks.find((t) => t.name.includes("hips") && t.name.endsWith(".position"));
    if (posTrack) pelvisTrack = extractPelvisYTrack(posTrack);
    clip.tracks = clip.tracks.filter((t) => !t.name.endsWith(".position"));
    if (pelvisTrack) clip.pelvisTrack = pelvisTrack;
    return clip;
  }
  const rawClip = gltf.animations?.[0];
  if (!rawClip) throw new Error("no animation in GLTF: " + url);
  const tracks = [];
  let pelvisTrack = null;
  for (const track of rawClip.tracks) {
    const [nodeName, property] = track.name.split(".");
    const resolved = resolveVrmBone(nodeName, vrm, avatar);
    if (!resolved) continue;
    const { vrmName, node } = resolved;
    if (property === "position" && (vrmName === "hips" || nodeName.toLowerCase().includes("hips"))) {
      pelvisTrack = extractPelvisYTrack(track);
      continue;
    }
    if (property !== "quaternion" || !(track instanceof THREE.QuaternionKeyframeTrack)) continue;
    tracks.push(new THREE.QuaternionKeyframeTrack(
      `${node.name}.${property}`,
      track.times,
      track.values.slice(),
    ));
  }
  const clip = new THREE.AnimationClip(url, rawClip.duration, tracks);
  if (pelvisTrack) clip.pelvisTrack = pelvisTrack;
  return clip;
}

export function createBody({ avatar, config, fetchImpl = (...a) => fetch(...a) }) {
  const s = {
    root: null,
    x: 0, z: 0, tx: 0, tz: 0, // where she is and where she is going, metres
    walk: 0, phase: 0, // walking blend 0..1 and stride phase
    sit: 0, sitTarget: 0,
    yaw: 0, // turned toward where she is walking
    thigh: 0.4, hipY: 0.85, baseY: 0,
    fwd: 1, // -1 on a VRM 0.x model, whose bones face the other way (see adopt)
    drop: 0, camLift: 0, camZ: 0,
    pat: 0,
    moved: null, // the device state's counter, once seen
    hearts: [],
  };
  const canvas = avatar.renderer.domElement;
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const sphere = new THREE.Sphere(new THREE.Vector3(), HEAD_RADIUS);
  const v = new THREE.Vector3();
  let heartMap = null;
  let stool = null;
  let roomSeat = null;
  let seatPhase = null;
  let seatCameraX = 0;
  const clips = {}; // action -> sampled, filtered tracks for the current model
  const clipMotion = createClipMotion();
  const legRest = new Map();
  const armRest = new Map();
  let clipIndex = null; // action -> file name, from index.json
  const hands = createGestures({ avatar, flip: () => s.fwd });

  // -- measuring a newly loaded body ----------------------------------------
  function adopt(root) {
    if (roomSeat) {
      roomSeat = null;
      seatPhase = null;
      s.sitTarget = 0;
    }
    s.root = root;
    s.baseY = root.position.y;
    s.x = s.tx = 0;
    s.z = s.tz = 0;
    s.sit = s.sitTarget;
    // three-vrm turns a VRM 0.x model half round to face the camera, so on
    // those "forward" for a bone is the other way about X. Measured on Manuka
    // (0.x): with the 1.0 sign her knees went behind her.
    s.fwd = avatar.vrm?.meta?.metaVersion === "0" ? -1 : 1;
    root.updateMatrixWorld(true);
    const hips = avatar._bone("hips");
    const thigh = avatar._bone("leftUpperLeg");
    const shin = avatar._bone("leftLowerLeg");
    if (hips) s.hipY = hips.getWorldPosition(v).y;
    if (thigh && shin) {
      const a = thigh.getWorldPosition(new THREE.Vector3());
      s.thigh = a.distanceTo(shin.getWorldPosition(v)) || 0.4;
    }
    legRest.clear();
    for (const name of ["leftUpperLeg", "leftLowerLeg", "leftFoot", "leftToes",
      "rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes"]) {
      const bone = avatar._bone(name);
      if (bone) legRest.set(name, bone.rotation.clone());
    }
    armRest.clear();
    for (const name of ARM_BONES) {
      const bone = avatar._bone(name);
      if (bone) armRest.set(name, bone.rotation.clone());
    }
    clipMotion.reset();
    for (const key of Object.keys(clips)) delete clips[key];
    loadClips();
  }

  async function loadClips() {
    const vrm = avatar.vrm;
    try {
      if (clipIndex === null) {
        const res = await fetchImpl(CLIPS_URL + "index.json", { credentials: "same-origin" });
        const manifest = res.ok ? await res.json() : {};
        clipIndex = manifest && typeof manifest === "object" &&
          !Array.isArray(manifest) ? manifest : {};
      }
    } catch (_) {
      clipIndex = {};
    }
    for (const [action, file] of Object.entries(clipIndex)) {
      if (!CLIP_ACTIONS.includes(action) || !validClipFile(file)) continue;
      try {
        const url = CLIPS_URL + encodeURIComponent(file);
        let clip = null;
        const lower = file.toLowerCase();
        if (lower.endsWith(".vrma")) {
          clip = await loadVrma(url, vrm);
        } else if (lower.endsWith(".glb") || lower.endsWith(".gltf")) {
          clip = await loadGltfClip(url, vrm, avatar);
        } else {
          clip = await loadMixamo(url, vrm, avatar);
        }
        if (!clip.tracks.length || !Number.isFinite(clip.duration) || clip.duration <= 0) {
          throw new Error("clip contains no usable motion");
        }
        if (avatar.vrm !== vrm) return; // the model changed while this loaded
        const allowedBones = CLIP_BONES[action] || CLIP_BONES.walk;
        const tracks = clip.tracks.flatMap((track) => {
          const [name, property] = track.name.split(".");
          const bone = vrm.scene.getObjectByName(name);
          const owned = [...allowedBones].some((key) => avatar._bone(key) === bone);
          return owned && property === "quaternion" &&
            track instanceof THREE.QuaternionKeyframeTrack ?
            [{ bone, interpolant: track.createInterpolant(),
              arm: [...ARM_BONES].some((key) => avatar._bone(key) === bone) }] : [];
        });
        if (!tracks.length) throw new Error("clip has no safe body tracks");
        clips[action] = { duration: clip.duration, tracks, pelvisTrack: clip.pelvisTrack || null };
        console.info("[kai-body] clip for", action, "from", file);
      } catch (e) {
        console.warn("[kai-body] could not load the clip for", action, e);
      }
    }
  }

  // -- motion -----------------------------------------------------------------
  function range() {
    // How far to either side she can go and still have her head in the frame.
    const cam = avatar.camera;
    const halfWidth = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2)) * (cam.position.z - s.z) * cam.aspect;
    // Reserve space for arms, hair and a gesture even at the edge of a walk.
    return clamp(halfWidth - 0.42, 0.04, 0.28);
  }

  let playbackPaused = false;
  let playbackSpeed = 1.0;
  let lastBlend = null;
  let lastAuthoredPelvisDelta = 0;

  function act(action) {
    if (GESTURES.includes(action)) return hands.play(action);
    if (!ACTIONS.includes(action)) return false;
    if (action === "start_walk") {
      const r = range();
      s.tx = Math.abs(s.x) < r * 0.5 ? (Math.random() < 0.5 ? -r : r) : s.x > 0 ? -r * 0.6 : r * 0.6;
      return true;
    }
    if (action === "stop_walk") {
      s.tx = s.x;
      s.tz = s.z;
      return true;
    }
    if (action === "sit_down" || action === "sit") {
      const anchor = globalThis.KaiCanvas?.scene === "indoor"
        ? avatar.scene.getObjectByName("Chair_Seat") : null;
      if (anchor) {
        roomSeat = anchor;
        seatPhase = "approach";
        const point = anchor.getWorldPosition(new THREE.Vector3());
        s.sitTarget = 0;
        s.tx = point.x;
        s.tz = point.z + 0.55;
        return true;
      }
      s.sitTarget = 1;
      s.tx = s.x;
      s.tz = s.z;
    } else {
      s.sitTarget = 0;
      if (roomSeat) {
        // Stand up before returning through the clear approach lane.
        seatPhase = "leave";
        const point = roomSeat.getWorldPosition(new THREE.Vector3());
        s.tx = point.x;
        s.tz = point.z + 0.55;
        return true;
      }
      if (action === "walk") {
        const r = range();
        s.tx = Math.abs(s.x) < r * 0.5 ? (Math.random() < 0.5 ? -r : r) : s.x > 0 ? -r * 0.6 : r * 0.6;
      } else if (action === "closer") {
        s.tz = clamp(s.z + 0.28, -0.5, 0.3);
      } else if (action === "back") {
        s.tz = clamp(s.z - 0.28, -0.5, 0.3);
      }
    }
    return true;
  }

  function ensureStool() {
    if (stool) return stool;
    stool = new THREE.Mesh(
      new THREE.CylinderGeometry(0.15, 0.12, 1, 28),
      new THREE.MeshStandardMaterial({ color: "#e9d8bf", roughness: 0.8, opacity: 0 }),
    );
    stool.visible = false;
    avatar.scene.add(stool);
    return stool;
  }

  function setX(name, x) {
    const bone = avatar._bone(name);
    if (bone) {
      const rest = legRest.get(name);
      if (rest) bone.rotation.set(x, rest.y, rest.z);
      else bone.rotation.x = x;
    }
  }

  const clipQuaternion = new THREE.Quaternion();
  function applyClip(action, weight, armWeight, seconds) {
    const clip = clips[action];
    if (!clip || (weight <= 0 && armWeight <= 0)) return;
    const time = seconds % clip.duration;
    for (const { bone, interpolant, arm } of clip.tracks) {
      const effective = arm ? handClipWeight(armWeight, hands.playing || hands.holding) : weight;
      if (effective <= 0) continue;
      clipQuaternion.fromArray(interpolant.evaluate(time));
      bone.quaternion.slerp(clipQuaternion, effective);
    }
  }

  function update(dt) {
    const vrm = avatar.vrm;
    if (!vrm) return;
    if (vrm.scene !== s.root) adopt(vrm.scene);
    const root = s.root;
    if (roomSeat && (globalThis.KaiCanvas?.scene !== "indoor" ||
        avatar.scene.getObjectByName("Chair_Seat") !== roomSeat)) {
      roomSeat = null;
      seatPhase = null;
      s.sitTarget = 0;
      s.tx = s.tz = 0;
    }
    if (roomSeat && Math.hypot(s.tx - s.x, s.tz - s.z) < 0.015) {
      if (seatPhase === "approach") {
        const point = roomSeat.getWorldPosition(new THREE.Vector3());
        s.tx = point.x;
        // The seated thigh contact lies about 10 cm ahead of the model root.
        s.tz = point.z - 0.10;
        seatPhase = "sit";
      } else if (seatPhase === "sit") {
        s.sitTarget = 1;
      } else if (seatPhase === "leave" && s.sit < 0.01) {
        roomSeat = null;
        seatPhase = null;
        s.tx = s.tz = 0;
      }
    }

    const effectiveDt = playbackPaused ? 0 : Math.max(0, dt) * playbackSpeed;

    // Sitting down and standing up; she only walks once she is up.
    s.sit = lerpTo(s.sit, s.sitTarget, 4.5, effectiveDt);
    if (Math.abs(s.sit - s.sitTarget) < 0.002) s.sit = s.sitTarget;

    // If the view got narrower (full body -> head and shoulders), where she
    // was standing may now be out of frame: she walks back into it.
    const reach = range();
    if (!roomSeat && Math.abs(s.tx) > reach) s.tx = clamp(s.tx, -reach, reach);

    const dx = s.tx - s.x;
    const dz = s.tz - s.z;
    const far = Math.hypot(dx, dz);
    const moving = far > 0.004 && s.sit < 0.06;
    s.walk = lerpTo(s.walk, moving ? Math.min(1, far / 0.14) : 0, 6, effectiveDt);
    let step = 0;
    if (moving) {
      step = Math.min(far, SPEED * effectiveDt * s.walk);
      s.x += (dx / far) * step;
      s.z += (dz / far) * step;
    }
    // Turn toward where she is going - most of the way, never her back to you.
    const heading = moving ? clamp(Math.atan2(dx, Math.abs(dz) + 0.15), -1.1, 1.1) : 0;
    s.yaw = lerpTo(s.yaw, heading, 6, effectiveDt);

    // Stride-to-clip phase synchronization (foot slip elimination):
    const walkDuration = clips.walk?.duration || 1.1;
    const strideCycleDistance = SPEED * (1.0 / (STRIDES * 0.5)); // ~0.454m
    const walkTimeDelta = moving && strideCycleDistance > 0
      ? (step / strideCycleDistance) * (walkDuration * 0.5)
      : 0;

    const clipDurations = {};
    for (const [k, c] of Object.entries(clips)) {
      clipDurations[k] = c.duration;
    }

    const blend = clipMotion.update(effectiveDt, {
      available: Object.keys(clips),
      durations: clipDurations,
      walk: s.walk,
      sit: s.sit,
      activity: avatar.currentActivity,
      quiet: avatar.quietMode,
      reduced: !!avatar.motionPreference?.matches,
      resting: avatar.restingTogether,
      handsBusy: !!(hands.playing || hands.holding),
      walkTimeDelta: moving ? walkTimeDelta : 0,
      speed: playbackSpeed,
      paused: playbackPaused,
    });
    lastBlend = blend;

    // Synchronize procedural leg phase to walk clip when walking with clip
    if (clips.walk && (s.walk > 0.05 || (blend.weights.walk || 0) > 0.05)) {
      s.phase = (blend.times.walk / walkDuration) * Math.PI * 2;
    } else if (moving) {
      s.phase += (step / SPEED) * STRIDES * Math.PI * 2;
    }

    // Authored pelvis vertical Y dynamics (bounce & sit drop)
    let authoredPelvisDelta = 0;
    let totalPelvisWeight = 0;
    for (const action of CLIP_ACTIONS) {
      const clip = clips[action];
      const w = blend.weights[action] || 0;
      if (clip?.pelvisTrack && w > 0.001) {
        authoredPelvisDelta += clip.pelvisTrack.sample(blend.times[action] || 0) * w;
        totalPelvisWeight += w;
      }
    }
    totalPelvisWeight = Math.min(1, totalPelvisWeight);
    lastAuthoredPelvisDelta = authoredPelvisDelta;

    const seatHeight = roomSeat?.getWorldPosition(new THREE.Vector3()).y;
    const drop = (roomSeat ? Math.max(0, s.baseY + s.hipY - seatHeight - 0.1)
      : s.thigh * 0.95) * s.sit;
    s.drop = drop;
    root.position.x = s.x;
    root.position.z = s.z;

    const proceduralBounce = Math.abs(Math.sin(s.phase)) * 0.012 * s.walk;
    const verticalBounce = totalPelvisWeight > 0.01
      ? proceduralBounce * (1 - totalPelvisWeight) + authoredPelvisDelta
      : proceduralBounce;

    root.position.y = s.baseY - drop + verticalBounce;

    // Legs and arms: a clip if there is one for what she is doing, else this.
    const swing = Math.sin(s.phase) * SWING * s.walk;
    const bend = SIT_BEND * s.sit;
    const f = s.fwd;
    setX("leftUpperLeg", f * (-swing - bend));
    setX("rightUpperLeg", f * (swing - bend));
    const knee = 0.65 * s.walk;
    // The knee bends as that leg swings back, and both bend to sit.
    setX("leftLowerLeg", f * (Math.max(0, Math.sin(s.phase)) * knee + bend));
    setX("rightLowerLeg", f * (Math.max(0, -Math.sin(s.phase)) * knee + bend));

    const walkClipWeight = Math.min(1,
      (blend.weights.walk || 0) +
      (blend.weights.start_walk || 0) +
      (blend.weights.stop_walk || 0)
    );
    const proceduralArmFactor = Math.max(0, 1 - walkClipWeight);
    setX("leftUpperArm", swing * 0.55 * proceduralArmFactor);
    setX("rightUpperArm", -swing * 0.55 * proceduralArmFactor);
    for (const [name, rest] of armRest) {
      const bone = avatar._bone(name);
      if (!bone) continue;
      if (name.endsWith("UpperArm")) {
        bone.rotation.y = rest.y;
        bone.rotation.z = rest.z;
      } else bone.rotation.copy(rest);
    }
    // Procedural pose is the base every frame. Clip tracks never include the
    // hips/root, neck/head, or fingers. Seated arm tracks apply only when
    // hands are free; gestures and held props always take hand ownership.
    for (const name of ["spine", "chest", "upperChest"]) {
      const bone = avatar._bone(name), rest = avatar.restRotations.get(name);
      if (bone && rest) { bone.rotation.y = rest.y; bone.rotation.z = rest.z; }
    }
    for (const name of ["leftFoot", "leftToes", "rightFoot", "rightToes"]) {
      const bone = avatar._bone(name), rest = legRest.get(name);
      if (bone && rest) bone.rotation.copy(rest);
    }
    for (const action of CLIP_ACTIONS) {
      applyClip(
        action,
        blend.weights[action] || 0,
        blend.armWeights[action] || 0,
        blend.times[action] || 0,
      );
    }
    // Hands over all of that: a gesture, or holding something.
    hands.update(effectiveDt, s.walk > 0.05);

    // Something to sit on, and the camera goes down with her so her face
    // stays where it was (a full-body view already shows all of it).
    if (roomSeat && stool) stool.visible = false;
    if (!roomSeat && (s.sit > 0.01 || stool?.visible)) {
      const seat = ensureStool();
      const top = s.baseY + s.hipY - s.thigh * 0.95 - 0.1;
      // Under her hips wherever they really are: the hip bone is not over the
      // model's origin, and she may have been turned in the wardrobe.
      // Under her thighs, wherever they really are: between the hips and the
      // knees, which also follows her if she has been turned in the wardrobe.
      const hips = avatar._bone("hips");
      const kneeL = avatar._bone("leftLowerLeg");
      const kneeR = avatar._bone("rightLowerLeg");
      if (hips && kneeL && kneeR) {
        hips.getWorldPosition(v);
        const knees = kneeL.getWorldPosition(new THREE.Vector3()).add(kneeR.getWorldPosition(new THREE.Vector3())).multiplyScalar(0.5);
        v.lerp(knees, 0.3);
      } else {
        v.set(s.x, 0, s.z);
      }
      seat.visible = s.sit > 0.01;
      seat.scale.y = Math.max(0.05, top);
      seat.position.set(v.x, top / 2, v.z);
      // Solid once she is down, so it sorts with her body like any object;
      // see-through only while it fades in.
      const solid = s.sit > 0.98;
      if (seat.material.transparent === solid) {
        seat.material.transparent = !solid;
        seat.material.needsUpdate = true;
      }
      seat.material.opacity = solid ? 1 : clamp(s.sit * 1.5, 0, 1);
    }
    // In the close-up views the camera follows her: down when she sits, and
    // part of the way when she steps closer or back, so her head stays in the
    // frame. Framing is measured as if she were standing (see _frameHead), and
    // her motion is added here - measuring her mid-motion and then adding the
    // motion again framed her belly (2026-09-30). The full-body view shows all
    // of her already and stays put.
    s.camLift = lerpTo(s.camLift, -s.drop, 5, dt);
    s.camZ = lerpTo(s.camZ, s.z * 0.6, 5, dt);
    const aim = avatar._frameAim;
    seatCameraX = lerpTo(seatCameraX, roomSeat ? s.x : 0, 5, dt);
    if (aim) {
      avatar.camera.position.x = seatCameraX;
      avatar.cameraTarget.x = seatCameraX;
      avatar.camera.lookAt(avatar.cameraTarget);
    }
    if (aim && config.framing !== "full") {
      avatar.camera.position.y = aim.y + s.camLift;
      avatar.cameraTarget.y = aim.y + s.camLift;
      avatar.camera.position.z = aim.z + s.camZ;
      avatar.camera.lookAt(avatar.cameraTarget);
    }

    // A pat: her head dips under the hand and wobbles, and hearts go up.
    if (s.pat > 0) {
      s.pat = Math.max(0, s.pat - dt);
      const k = Math.sin(Math.PI * (1 - s.pat / PAT_SECONDS)) * (avatar.motionPreference?.matches ? 0.3 : 1);
      const head = avatar._bone("head");
      const neck = avatar._bone("neck");
      if (head) {
        head.rotation.x += 0.13 * k * s.fwd;
        head.rotation.z += Math.sin(avatar.time * 11) * 0.05 * k;
      }
      if (neck) neck.rotation.x += 0.06 * k * s.fwd;
    }
    s.hearts = s.hearts.filter((heart) => {
      heart.age += dt;
      const k = heart.age / 1.2;
      heart.sprite.position.y += dt * 0.09;
      heart.sprite.position.x += Math.sin(heart.age * 5 + heart.seed) * dt * 0.05;
      heart.sprite.material.opacity = clamp(1.4 - k * 1.4, 0, 1);
      if (k < 1) return true;
      avatar.scene.remove(heart.sprite);
      heart.sprite.material.dispose();
      return false;
    });
  }

  // -- touch ----------------------------------------------------------------------
  function overHead(event) {
    const head = avatar._bone("head");
    if (!head) return false;
    const rect = canvas.getBoundingClientRect();
    ndc.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
    raycaster.setFromCamera(ndc, avatar.camera);
    head.getWorldPosition(sphere.center);
    sphere.center.y += 0.07; // the skull sits above the head bone, which is at its base
    return raycaster.ray.intersectsSphere(sphere);
  }

  function pat() {
    const head = avatar._bone("head");
    if (!head) return;
    head.getWorldPosition(sphere.center);
    sphere.center.y += 0.07;
    s.pat = PAT_SECONDS;
    avatar.setKaiState("happy"); // at once; the feed confirms it a moment later
    heartMap ??= heartTexture();
    for (let i = 0; i < (avatar.motionPreference?.matches ? 0 : 4); i++) {
      const sprite = new THREE.Sprite(
        new THREE.SpriteMaterial({ map: heartMap, transparent: true, depthWrite: false, depthTest: false }),
      );
      sprite.scale.setScalar(0.045 + Math.random() * 0.02);
      // Either side of her head, not above it: the head-and-shoulders view
      // ends just over her hair, and hearts up there were out of frame.
      sprite.position.copy(sphere.center);
      sprite.position.x += (i % 2 ? 1 : -1) * (0.1 + Math.random() * 0.06);
      sprite.position.y += -0.05 + Math.random() * 0.07;
      sprite.position.z += 0.12;
      sprite.renderOrder = 20;
      avatar.scene.add(sprite);
      s.hearts.push({ sprite, age: -i * 0.12, seed: Math.random() * 6 });
    }
    fetchImpl("/device/touch", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ where: "head" }),
    }).catch(() => {});
    window.dispatchEvent(new CustomEvent("kai-pat"));
  }

  let down = null;
  canvas.addEventListener("pointerdown", (e) => {
    down = { x: e.clientX, y: e.clientY, at: performance.now() };
  });
  canvas.addEventListener("pointerup", (e) => {
    const from = down;
    down = null;
    if (!from || avatar.orbit?.active) return; // the wardrobe is open: a drag turns her
    const still = Math.hypot(e.clientX - from.x, e.clientY - from.y) < 8;
    if (still && performance.now() - from.at < 600 && overHead(e)) pat();
  });
  let lastHover = 0;
  canvas.addEventListener("pointermove", (e) => {
    const now = performance.now();
    if (avatar.orbit?.active || now - lastHover < 80) return;
    lastHover = now;
    canvas.style.cursor = overHead(e) ? "pointer" : "";
  });

  // -- what the backend asks for ----------------------------------------------------
  window.addEventListener("kai-motion", (e) => {
    const { motion, moved } = e.detail || {};
    if (s.moved === null) {
      // The first frame after the page opened: be where she already was.
      s.moved = moved;
      if (motion === "sit") s.sit = s.sitTarget = 1;
      // Reconstruct the two gestures that leave a prop in her hand. Feed
      // consumes its apple and must not restore an invisible held prop.
      if (motion === "pickup") hands.holdNow();
      else if (motion === "drink") hands.holdNow("cup");
      return;
    }
    if (moved !== s.moved) {
      s.moved = moved;
      act(motion);
    }
  });

  window.addEventListener("kai-touch-action", (e) => {
    const action = e.detail?.action;
    if (action === "pat") pat();
    else if (GESTURES.includes(action)) hands.play(action);
  });
  const cancelMotion = () => {
    hands.cancel();
    s.tx = s.x;
    s.tz = s.z;
  };
  window.addEventListener("kai-speech-interrupt", cancelMotion);
  window.addEventListener("kai-motion-cancel", cancelMotion);

  async function ask(action) {
    const res = await fetchImpl("/device/motion", {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ motion: action }),
    }).catch(() => null);
    // No backend on this origin (the standalone viewer): just do it here.
    if (!res?.ok) act(action);
  }

  return {
    update,
    act,
    ask,
    pat,
    get yaw() {
      return s.yaw;
    },
    // How far her body is from where it stands: down while seated, and where
    // she has walked to. The camera frames her as if standing (_frameHead).
    get offset() {
      return { y: -s.drop, z: s.z };
    },
    get state() {
      return {
        x: s.x, z: s.z, sit: s.sit, walking: s.walk > 0.05, clips: Object.keys(clips),
        gesture: hands.playing, holding: hands.holding,
      };
    },
    review: {
      get state() {
        const leftFoot = avatar._bone("leftFoot");
        const rightFoot = avatar._bone("rightFoot");
        const lfPos = leftFoot ? leftFoot.getWorldPosition(new THREE.Vector3()) : null;
        const rfPos = rightFoot ? rightFoot.getWorldPosition(new THREE.Vector3()) : null;
        return {
          weights: lastBlend ? { ...lastBlend.weights } : {},
          armWeights: lastBlend ? { ...lastBlend.armWeights } : {},
          times: lastBlend ? { ...lastBlend.times } : {},
          activeTransition: lastBlend?.activeTransition || null,
          x: s.x,
          y: s.root?.position?.y ?? s.baseY,
          z: s.z,
          sit: s.sit,
          walk: s.walk,
          pelvisDelta: lastAuthoredPelvisDelta,
          leftFootHeight: lfPos ? lfPos.y : 0,
          rightFootHeight: rfPos ? rfPos.y : 0,
          footContacts: {
            left: lfPos ? lfPos.y <= 0.045 : false,
            right: rfPos ? rfPos.y <= 0.045 : false,
          },
          availableClips: Object.keys(clips),
          paused: playbackPaused,
          speed: playbackSpeed,
        };
      },
      playAction(name) {
        return act(name);
      },
      setPaused(p) {
        playbackPaused = !!p;
      },
      isPaused() {
        return playbackPaused;
      },
      setSpeed(sp) {
        playbackSpeed = Math.max(0.05, Math.min(3.0, Number(sp) || 1.0));
      },
      getSpeed() {
        return playbackSpeed;
      },
      scrub(action, time) {
        clipMotion.scrub(action, Number(time) || 0);
      },
      getClips() {
        return { ...clips };
      },
    },
    // A "Move" row in the wardrobe panel, under the persona cards.
    mount(hud) {
      const body = hud?.querySelector(".body");
      if (!body) return;
      if (!document.getElementById("kai-body-css")) {
        const style = document.createElement("style");
        style.id = "kai-body-css";
        style.textContent = STYLES;
        document.head.append(style);
      }
      const wrap = document.createElement("div");
      for (const [title, actions, name] of [
        ["Move", ACTIONS, (a) => a[0].toUpperCase() + a.slice(1)],
        ["Hands", GESTURES, (a) => LABELS[a]],
      ]) {
        const row = document.createElement("div");
        row.className = "moves";
        row.setAttribute("role", "group");
        row.setAttribute("aria-label", title);
        for (const action of actions) {
          const b = document.createElement("button");
          b.type = "button";
          b.textContent = name(action);
          b.addEventListener("click", () => ask(action));
          row.append(b);
        }
        const label = document.createElement("label");
        label.className = "t";
        label.textContent = title;
        wrap.append(label, row);
      }
      const first = body.children[0];
      if (first) first.after(wrap);
      else body.append(wrap);
    },
  };
}
