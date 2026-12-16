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
import { createAuthoredMotion } from "./authored-motion.js";
import { createGestures, GESTURES, LABELS } from "./gestures.js";
import { CLIP_ACTIONS, createClipMotion, handClipWeight, loopSample, validClipFile } from "./clip-motion.js";

const SPEED = 0.42; // metres a second, a stroll
const STRIDES = 1.85; // strides a second while walking
const SWING = 0.42; // how far a thigh swings, radians
const SIT_BEND = 1.45; // thigh forward and shin back when seated, radians
const PAT_SECONDS = 1.3;
const HEAD_RADIUS = 0.13;
const CLIPS_URL = "/avatar/clips/";
const ACTIONS = ["walk", "sit", "stand", "closer", "back"];
const CLIP_BONES = {
  idle: new Set(["spine", "chest", "upperChest",
    "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
    "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand"]),
  walk: new Set(["spine", "chest", "upperChest", "leftUpperLeg", "leftLowerLeg",
    "leftFoot", "leftToes", "rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes"]),
  sit: new Set(["spine", "chest", "upperChest", "leftUpperLeg", "leftLowerLeg",
    "leftFoot", "leftToes", "rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes",
    "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
    "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand"]),
};
const SIT_ARMS = new Set(["leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
  "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand"]);

const STYLES = `
.kai-hud .moves{display:grid;grid-template-columns:repeat(5,1fr);gap:6px}
.kai-hud .moves button{padding:5px 2px;cursor:pointer;font:inherit;font-size:11px;color:inherit;
  background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:8px}
.kai-hud .moves button:hover{background:rgba(255,255,255,.1)}
`;

// Mixamo's skeleton, bone for bone, in VRM's names.
const MIXAMO = {
  mixamorigHips: "hips", mixamorigSpine: "spine", mixamorigSpine1: "chest", mixamorigSpine2: "upperChest",
  mixamorigNeck: "neck", mixamorigHead: "head",
  mixamorigLeftShoulder: "leftShoulder", mixamorigLeftArm: "leftUpperArm", mixamorigLeftForeArm: "leftLowerArm",
  mixamorigLeftHand: "leftHand", mixamorigRightShoulder: "rightShoulder", mixamorigRightArm: "rightUpperArm",
  mixamorigRightForeArm: "rightLowerArm", mixamorigRightHand: "rightHand",
  mixamorigLeftUpLeg: "leftUpperLeg", mixamorigLeftLeg: "leftLowerLeg", mixamorigLeftFoot: "leftFoot",
  mixamorigLeftToeBase: "leftToes", mixamorigRightUpLeg: "rightUpperLeg", mixamorigRightLeg: "rightLowerLeg",
  mixamorigRightFoot: "rightFoot", mixamorigRightToeBase: "rightToes",
};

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

// A Mixamo clip, rewritten onto this VRM's normalized bones. After the
// three-vrm example (loadMixamoAnimation); the hips' travel is dropped, because
// where she goes is decided here, not by the clip.
async function loadMixamo(url, vrm) {
  const { FBXLoader } = await import("three/addons/loaders/FBXLoader.js");
  const asset = await new FBXLoader().loadAsync(url);
  const clip = THREE.AnimationClip.findByName(asset.animations, "mixamo.com") || asset.animations[0];
  if (!clip) throw new Error("no animation in " + url);
  const restInverse = new THREE.Quaternion();
  const parentRest = new THREE.Quaternion();
  const q = new THREE.Quaternion();
  const old = vrm.meta?.metaVersion === "0";
  const tracks = [];
  for (const track of clip.tracks) {
    const [rigName, property] = track.name.split(".");
    const node = vrm.humanoid?.getNormalizedBoneNode(MIXAMO[rigName]);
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
  return new THREE.AnimationClip(url, clip.duration, tracks);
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
  // Keep the pose, drop the travel: see loadMixamo.
  clip.tracks = clip.tracks.filter((track) => !track.name.endsWith(".position"));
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
  const authored = createAuthoredMotion(avatar, fetchImpl);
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
    for (const name of SIT_ARMS) {
      const bone = avatar._bone(name);
      if (bone) armRest.set(name, bone.rotation.clone());
    }
    clipMotion.reset();
    for (const key of Object.keys(clips)) delete clips[key];
    loadClips();
    authored.load(avatar.vrm);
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
        const clip = file.toLowerCase().endsWith(".vrma") ? await loadVrma(url, vrm) : await loadMixamo(url, vrm);
        if (!clip.tracks.length || !Number.isFinite(clip.duration) || clip.duration <= 0) {
          throw new Error("clip contains no usable motion");
        }
        if (avatar.vrm !== vrm) return; // the model changed while this loaded
        const tracks = clip.tracks.flatMap((track) => {
          const [name, property] = track.name.split(".");
          const bone = vrm.scene.getObjectByName(name);
          const owned = [...CLIP_BONES[action]].some((key) => avatar._bone(key) === bone);
          return owned && property === "quaternion" &&
            track instanceof THREE.QuaternionKeyframeTrack ?
            [{ bone, interpolant:track.createInterpolant(),
              arm:action !== "walk" && [...SIT_ARMS].some((key) => avatar._bone(key) === bone) }] : [];
        });
        if (!tracks.length) throw new Error("clip has no safe body tracks");
        clips[action] = { duration:clip.duration, tracks };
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

  function act(action) {
    if (!GESTURES.includes(action) && !ACTIONS.includes(action)) return false;
    window.dispatchEvent(new Event("kai-motion-started"));
    if (GESTURES.includes(action)) return hands.play(action);
    if (!ACTIONS.includes(action)) return false;
    if (action === "sit") {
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
  const loopStartQuaternion = new THREE.Quaternion();
  const loopEndQuaternion = new THREE.Quaternion();
  function applyClip(action, weight, armWeight, seconds) {
    const clip = clips[action];
    if (!clip || (weight <= 0 && armWeight <= 0)) return;
    const { time, seam } = loopSample(seconds, clip.duration);
    for (const { bone, interpolant, arm } of clip.tracks) {
      const effective = arm ? handClipWeight(armWeight, hands.playing || hands.holding) : weight;
      if (effective <= 0) continue;
      clipQuaternion.fromArray(interpolant.evaluate(time));
      if (seam > 0) {
        loopStartQuaternion.fromArray(interpolant.evaluate(0));
        loopEndQuaternion.fromArray(interpolant.evaluate(clip.duration));
        if (loopStartQuaternion.angleTo(loopEndQuaternion) > .03)
          clipQuaternion.slerp(loopStartQuaternion, seam);
      }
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
        s.tz = point.z + (authored.ready ? .16 : -.10);
        seatPhase = "sit";
      } else if (seatPhase === "sit") {
        s.sitTarget = 1;
      } else if (seatPhase === "leave" && s.sit < 0.01) {
        roomSeat = null;
        seatPhase = null;
        s.tx = s.tz = 0;
      }
    }

    authored.restore();
    const useAuthored = authored.ready && !avatar.motionPreference?.matches;
    // Sitting down and standing up; she only walks once she is up.
    s.sit = useAuthored && roomSeat
      ? s.sit + Math.sign(s.sitTarget-s.sit)*Math.min(Math.abs(s.sitTarget-s.sit),dt/2)
      : lerpTo(s.sit, s.sitTarget, 4.5, dt);
    if (Math.abs(s.sit - s.sitTarget) < 0.002) s.sit = s.sitTarget;

    // If the view got narrower (full body -> head and shoulders), where she
    // was standing may now be out of frame: she walks back into it.
    const reach = range();
    if (!roomSeat && Math.abs(s.tx) > reach) s.tx = clamp(s.tx, -reach, reach);

    const dx = s.tx - s.x;
    const dz = s.tz - s.z;
    const far = Math.hypot(dx, dz);
    const moving = far > 0.004 && s.sit < 0.06;
    s.walk = lerpTo(s.walk, moving ? Math.min(1, far / 0.14) : 0, 6, dt);
    let travel = 0;
    if (moving) {
      const step = Math.min(far, SPEED * dt * s.walk);
      travel = step;
      s.x += (dx / far) * step;
      s.z += (dz / far) * step;
      s.phase += (step / SPEED) * STRIDES * Math.PI * 2;
    }
    // Turn toward where she is going - most of the way, never her back to you.
    const heading = moving ? (useAuthored ? Math.atan2(dx,dz)
      : clamp(Math.atan2(dx, Math.abs(dz) + .15), -1.1, 1.1)) : 0;
    const turn = THREE.MathUtils.euclideanModulo(heading-s.yaw+Math.PI,Math.PI*2)-Math.PI;
    s.yaw += turn * (1-Math.exp(-6*dt));

    const seatHeight = roomSeat?.getWorldPosition(new THREE.Vector3()).y;
    const drop = (roomSeat ? Math.max(0, s.baseY + s.hipY - seatHeight - 0.1)
      : s.thigh * 0.95) * s.sit;
    s.drop = drop;
    root.position.x = s.x;
    root.position.z = s.z;
    root.position.y = useAuthored && (roomSeat || s.sit < .001)
      ? s.baseY : s.baseY - drop + Math.abs(Math.sin(s.phase)) * .012 * s.walk;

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
    setX("leftUpperArm", swing * 0.55);
    setX("rightUpperArm", -swing * 0.55);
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
    const blend = clipMotion.update(dt, { available:Object.keys(clips), walk:s.walk,
      sit:s.sit, activity:avatar.currentActivity, quiet:avatar.quietMode,
      reduced:!!avatar.motionPreference?.matches, resting:avatar.restingTogether,
      handsBusy:!!(hands.playing || hands.holding) });
    for (const action of CLIP_ACTIONS)
      applyClip(action, blend.weights[action], blend.armWeights[action] || 0,
        blend.times[action]);
    if (useAuthored && (roomSeat || s.sit < .001)) {
      authored.apply(dt, { sit:s.sit, sitting:s.sitTarget > .5,
        distance:travel, walking:moving, handsBusy:!!(hands.playing || hands.holding),
        reduced:false });
    }
    // Hands over all of that: a gesture, or holding something.
    hands.update(dt, s.walk > 0.05);
    authored.captureHands();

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
  function headHit(event) {
    const head = avatar._bone("head");
    if (!head || avatar.presentation?.state.split) return null;
    const side=avatar.presentation?.headSide?.(event);
    if(side!==undefined)return side;
    const rect = canvas.getBoundingClientRect();
    ndc.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
    raycaster.setFromCamera(ndc, avatar.presentation?.camera ?? avatar.camera);
    head.getWorldPosition(sphere.center);
    sphere.center.y += 0.07; // the skull sits above the head bone, which is at its base
    return raycaster.ray.intersectsSphere(sphere)?0:null;
  }

  function pat(side=0) {
    const head = avatar._bone("head");
    if (!head) return;
    head.getWorldPosition(sphere.center);
    sphere.center.y += 0.07;
    const portrait=avatar.presentation?.pat?.(side);
    s.pat = portrait ? 0 : PAT_SECONDS;
    avatar.setKaiState("happy"); // at once; the feed confirms it a moment later
    if(!portrait)heartMap ??= heartTexture();
    for (let i = 0; i < (portrait || avatar.motionPreference?.matches ? 0 : 4); i++) {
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

  let down = null, lastTap=-Infinity;
  canvas.addEventListener("pointercancel", () => { down=null; });
  canvas.addEventListener("pointerdown", (e) => {
    down = e.isPrimary && e.button===0 ?
      { x:e.clientX, y:e.clientY, at:performance.now(), id:e.pointerId } : null;
  });
  canvas.addEventListener("pointerup", (e) => {
    const from = down;
    down = null;
    if (!from || from.id!==e.pointerId || avatar.orbit?.active) return;
    const still = Math.hypot(e.clientX - from.x, e.clientY - from.y) < 8;
    const now=performance.now();
    if(!still || now-from.at>=600 || now-lastTap<120)return;
    const side=headHit(e);
    if(side!==null){lastTap=now;pat(side);}
  });
  let lastHover = 0;
  canvas.addEventListener("pointermove", (e) => {
    if (down?.id === e.pointerId && Math.hypot(e.clientX - down.x, e.clientY - down.y) >= 8) down = null;
    const now = performance.now();
    if (avatar.orbit?.active || now - lastHover < 80) return;
    lastHover = now;
    canvas.style.cursor = headHit(e)!==null ? "pointer" : "";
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
        gesture: hands.playing, holding: hands.holding, patting:s.pat>0,
        authored: authored.ready, authoredPhase: authored.phase,
      };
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
