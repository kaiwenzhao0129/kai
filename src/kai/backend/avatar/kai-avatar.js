// kai-avatar.js — Module 35 (Companion), 3D upgrade.
//
// A VRM avatar for Kai, rendered on the Venus iGPU, replacing the 2D mood
// markers in backend/_face.py. It consumes the same /device/stream SSE feed the
// 2D face did — {activity, emotion, expression, attention, gaze:{yaw,pitch}} —
// so the brain never learns about blendshapes: it emits an emotion, the
// companion controller turns it into a VRM `expression` preset, and this only
// renders what it is told.
//
// No bundler. Loaded as an ES module via the importmap in index.html.
//
// Public API (also on window, for the console and the backend feed):
//   setKaiState(state)        — string emotion, alias, or a full state object
//   updateMouthSync(phoneme, level) — mouth shape 'A'|'I'|'U'|'E'|'O'|null, open 0..1
//   connectFeed(url)          — wire to the SSE device stream (auto-called)
//   KaiAvatar                 — the live instance, for poking from the console
//   KaiWardrobe               — character/outfit/accessory swaps (wardrobe/bridge.js)
//   KaiCanvas                 — the board beside her and the scene behind (canvas/canvas.js)
//
// Models are owned by the wardrobe (wardrobe/wardrobe.js): it loads, swaps and
// disposes them, and `avatar.vrm` always points at whatever is live. Characters
// and outfits are listed in kai-catalog.js. On a swap the emotion, pose, blink
// and gaze state below carry straight over — they live on the Avatar, not the VRM.

import * as THREE from "three";
import { VRMExpressionPresetName } from "@pixiv/three-vrm";
import { Wardrobe } from "./wardrobe/wardrobe.js";
import { createWardrobeAPI } from "./wardrobe/bridge.js";
import { createWardrobeHUD } from "./wardrobe/hud.js";
import { OutfitSets } from "./wardrobe/outfits.js";
import { createPersonas } from "./wardrobe/personas.js";
import { createPresets } from "./wardrobe/presets.js";
import { KAI_CATALOG } from "./kai-catalog.js";
import { createBody } from "./body.js";
import { createAmbientMotion } from "./ambient-motion.js";

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

const CONFIG = {
  character: null, // null → KAI_CATALOG.defaultCharacter; or ?character=<id>
  variant: null, // null → that character's defaultVariant; or ?variant=...
  // 'sequential' frees the old model before fetching the next: lowest peak VRAM
  // on the iGPU (Manuka alone carries ~460 face morph targets). 'overlap' keeps
  // the old one on screen during the fetch instead.
  swapStrategy: "sequential",
  // Re-aim the camera at the new head height when the CHARACTER changes (outfit
  // swaps keep the camera exactly where it is). Offset is head-bone → camera y.
  autoFrame: true,
  // What the camera shows, from her head height so it fits any body:
  //   head  - head and shoulders, the web page as it has always been
  //   waist - waist up
  //   full  - her whole body, for the device on a desk
  // `?framing=waist` or `?framing=full` picks one per page.
  framing: "head",
  frameOffset: 0.0,
  feedUrl: "/device/ws", // mood and worker telemetry
  // How fast expression weights chase their targets. Per-second rate fed to an
  // exponential smoother, so it is frame-rate independent — see lerpTowards().
  expressionResponse: 9.0,
  mouthResponse: 24.0, // lip-sync: ~40 ms to settle, fast enough for syllables
  poseResponse: 6.0, // head tilt / lean, a touch slower than the face
  gazeResponse: 12.0, // eyes settle fastest
  breathRate: 0.28, // breaths per second-ish (sin frequency, Hz)
  breathDepth: 0.035, // radians of spine/chest sway
  blinkMinS: 3.0,
  blinkMaxS: 7.0,
  blinkDownS: 0.06, // eyelid closing time
  blinkUpS: 0.11, // and opening, a little slower, reads as natural
  saccadeMinS: 1.2,
  saccadeMaxS: 4.5,
  saccadeAmp: 0.045, // radians of eye wander
  // Idle motion (Stage C). A companion at rest should stand, shift its weight and
  // glance around - not hang frozen in the VRM's T-pose. Everything here layers
  // over the captured rest pose so nothing accumulates or fights the emotion pose.
  idleArmDown: 1.18, // radians the upper arms drop from the T-pose to the sides
  idleElbowBend: 0.12, // a little bend so the arms are not ramrod-straight
  swayAmp: 0.022, // maximum radians of a held balance shift
  lookAroundMinS: 5.0, // how often the gaze wanders to a new point in the room...
  lookAroundMaxS: 13.0,
  lookAroundAmp: 0.22, // ...how far it goes (radians)...
  lookAroundHoldS: 1.7, // ...and how long it rests there before coming back
  headFollowGaze: 0.28, // the head turns this fraction of the way toward the gaze
  pointerGazeYaw: 0.5, // radians the gaze swings to follow the cursor across a page
  pointerGazePitch: 0.32,
  pointerGazeHoldS: 2.5, // how long she keeps looking where you last pointed
  idleResponse: 1.2, // how fast the idle rhythm follows a change of mood (1/s)
  orbitSpeed: 0.012, // radians of turn per pixel dragged, in the wardrobe
  orbitResponse: 10, // how closely the turn follows the drag (1/s)
  orbitReturn: 3, // how fast she turns back when the wardrobe closes (1/s)
};

// ---------------------------------------------------------------------------
// Idle rhythm by mood (2026-09-29, the owner's v1.1 brief item 10).
//
// The same breathing, eye darts, look-around and sway, paced by how she feels:
// multipliers on the CONFIG values above, blended toward the current emotion
// (CONFIG.idleResponse) so a change of mood settles in over a second or two
// instead of snapping. `breath` is rate and `depth` is amplitude; `saccade` is
// the *interval* between eye darts (higher = calmer); `look` scales how far and
// how often she looks around; `sway` the weight shift; `droop` tips the head
// down (radians), for the low moods.
// ---------------------------------------------------------------------------
const IDLE = {
  neutral:   { breath: 1.0,  depth: 1.0,  saccade: 1.0, look: 1.0, sway: 1.0, droop: 0 },
  relaxed:   { breath: 0.8,  depth: 1.25, saccade: 1.3, look: 0.8, sway: 1.2, droop: 0 },
  happy:     { breath: 1.1,  depth: 1.05, saccade: 0.9, look: 1.1, sway: 1.1, droop: 0 },
  excited:   { breath: 1.45, depth: 1.2,  saccade: 0.6, look: 1.3, sway: 1.4, droop: -0.02 },
  surprised: { breath: 1.3,  depth: 1.1,  saccade: 0.8, look: 0.7, sway: 0.8, droop: -0.02 },
  confused:  { breath: 1.0,  depth: 1.0,  saccade: 0.9, look: 1.25, sway: 1.0, droop: 0 },
  sad:       { breath: 0.75, depth: 0.8,  saccade: 1.6, look: 0.5, sway: 0.7, droop: 0.07 },
  concerned: { breath: 1.1,  depth: 0.9,  saccade: 0.8, look: 0.6, sway: 0.8, droop: 0.035 },
  annoyed:   { breath: 1.2,  depth: 1.1,  saccade: 0.7, look: 0.4, sway: 0.6, droop: 0 },
  angry:     { breath: 1.35, depth: 1.2,  saccade: 0.7, look: 0.3, sway: 0.5, droop: 0 },
};
const CONSOLIDATION_IDLE = {
  breath: 0.72, depth: 0.82, saccade: 1.55, look: 0.55, sway: 0.68, droop: -0.025,
};

// ---------------------------------------------------------------------------
// The emotion → VRM mapping.
//
// Kai's eight emotions (backend/device.py EMOTIONS) are the six VRM presets
// plus `confused` and `excited`, which VRM has no blendshape for. Those two are
// expressed as blends of presets plus a pose, which is exactly the translation
// the comment in device.py says the companion controller exists to do — we just
// do the last step of it here, in the renderer, where the geometry lives.
//
// Each state is:  { expr: {presetOrName: weight}, pose: {tilt, lean, browHint} }
//   expr  — target expression weights, lerped, not snapped.
//   pose  — head tilt (z), forward lean (x), and a "brow hint" that stands in
//           for brow-down/squint on models whose VRM lacks a brow expression:
//           a small partial-blink that reads as a squint without closing the
//           eyes. If the model DOES define custom `browDown`/`squint`
//           expressions, list them in `expr` and they win — unknown names are
//           silently ignored by hasExpression().
// ---------------------------------------------------------------------------

const P = VRMExpressionPresetName; // {happy, angry, sad, relaxed, surprised, neutral, blink, aa, ...}

const STATES = {
  // The six that are VRM presets outright.
  neutral: { expr: { [P.Neutral]: 1.0 }, pose: {} },
  happy: { expr: { [P.Happy]: 1.0 }, pose: { tilt: 0.04 } },
  sad: { expr: { [P.Sad]: 1.0 }, pose: { lean: -0.03, tilt: -0.02 } },
  angry: { expr: { [P.Angry]: 1.0 }, pose: { lean: 0.05, browHint: 0.35 } },
  relaxed: { expr: { [P.Relaxed]: 1.0 }, pose: {} },
  surprised: { expr: { [P.Surprised]: 1.0 }, pose: { lean: -0.05 } },

  // The two that are not — blended, with a pose to carry the difference.
  // confused: a little sad, a little surprised, head cocked. Reads as "that
  // does not add up" rather than either ingredient alone.
  confused: {
    expr: { [P.Sad]: 0.35, [P.Surprised]: 0.35, browDown: 0.3, squint: 0.2 },
    pose: { tilt: 0.14, browHint: 0.25 },
  },
  // excited: brighter and more surprised than happy, chin up, no squint.
  excited: {
    expr: { [P.Happy]: 0.85, [P.Surprised]: 0.4 },
    pose: { lean: 0.04, tilt: -0.03 },
  },
  // annoyed: irritation at a thing, not hostility - a light frown, chin down.
  annoyed: {
    expr: { [P.Angry]: 0.35, browDown: 0.3 },
    pose: { tilt: -0.04, browHint: 0.2 },
  },
  // concerned: worry for someone - a soft sad, head tilted, leaning in.
  concerned: {
    expr: { [P.Sad]: 0.5, [P.Surprised]: 0.1 },
    pose: { lean: 0.04, tilt: 0.07 },
  },
};

// Activities (backend ACTIVITIES: idle, listening, thinking, speaking) are an
// orthogonal axis. They do not replace the emotion; they add a small overlay —
// this is the "neutral-while-idle vs neutral-while-thinking" distinction the
// device.py docstring insists a renderer must be able to show.
const ACTIVITY_OVERLAY = {
  idle: {},
  listening: { pose: { tilt: 0.06 } }, // head cocked, attentive
  thinking: { pose: { browHint: 0.2, lean: 0.015 }, gazeDrift: 0.025 },
  speaking: {}, // mouth is driven by updateMouthSync, so nothing here
};

// The persona's flavour names (from deploy/personas/poised-confidante.toml and
// the phase-5 spec) resolve onto the real vocabulary, so either can be sent.
const ALIASES = {
  amused: "happy",
  teasing: { emotion: "happy", pose: { tilt: 0.16 } }, // happy + a knowing head-tilt
  focused: { emotion: "neutral", activity: "thinking" }, // neutral + brow-down/squint
  playful: "excited",
  content: "relaxed",
  puzzled: "confused",
};

// Viseme stub mapping (Phase D1). VRM's mouth presets are aa/ih/ou/ee/oh.
const VISEME = {
  A: P.Aa,
  I: P.Ih,
  U: P.Ou,
  E: P.Ee,
  O: P.Oh,
};

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

// Frame-rate-independent approach-to-target. `response` is roughly "how many
// e-folds per second"; dt is the frame time. This is the well-behaved cousin of
// THREE.MathUtils.lerp(current, target, k): same idea, but the step adapts to
// the frame length so a 30fps and a 144fps machine settle at the same speed.
function lerpTowards(current, target, response, dt) {
  const k = 1 - Math.exp(-response * dt);
  return THREE.MathUtils.lerp(current, target, k);
}

function randRange(a, b) {
  return a + Math.random() * (b - a);
}

// ---------------------------------------------------------------------------
// The avatar
// ---------------------------------------------------------------------------

class Avatar {
  constructor(container) {
    this.container = container;
    this.clock = new THREE.Clock();
    this.time = 0;

    // Expression weight state: what each expression is now, and where it is
    // headed. The render loop closes the gap every frame — nothing is ever
    // snapped to a target.
    this.exprCurrent = {}; // {name: weight}
    this.exprTarget = {}; // {name: weight}
    // Mouth shapes, driven separately from emotion. One weight per shape, each
    // chasing its own target, so switching aa -> ih closes aa on the way rather
    // than leaving it stuck at whatever it last reached.
    this.visemeTarget = {}; // {aa: 0..1, ih: ..., ...}
    this.visemeCurrent = {};

    // Pose targets (added on top of the captured rest pose).
    this.poseTarget = { tilt: 0, lean: 0, browHint: 0 };
    this.poseCurrent = { tilt: 0, lean: 0, browHint: 0 };

    // Gaze: base direction from the backend feed, plus autonomous saccade.
    this.gazeBase = { yaw: 0, pitch: 0 };
    this.gazeSaccade = { yaw: 0, pitch: 0 };
    this.gazeCurrent = { yaw: 0, pitch: 0 };
    this.gazeDrift = 0; // extra wander while "thinking"

    // Blink is a transient pulse layered over whatever the eyes are doing.
    this.blinkWeight = 0;
    this.blinkPhase = "idle"; // idle | closing | opening
    this.blinkNextAt = randRange(CONFIG.blinkMinS, CONFIG.blinkMaxS);
    this.blinkT = 0;

    this.saccadeNextAt = randRange(CONFIG.saccadeMinS, CONFIG.saccadeMaxS);
    this.saccadeT = 0;

    // A slow "look across the room and back", layered on top of the micro-saccades.
    this.lookAround = { yaw: 0, pitch: 0 };
    this.lookAroundT = 0;
    this.lookAroundNextAt = randRange(CONFIG.lookAroundMinS, CONFIG.lookAroundMaxS);
    this._lookingAround = false;

    // Where a pointer last asked her to look; overrides the idle look-around while
    // fresh, then expires back to it. Set by lookToward() from a mousemove handler.
    this.pointerGaze = null; // {yaw, pitch, until}

    // The idle rhythm, blended toward the current mood's row of IDLE. Breath
    // and sway run on accumulated phase, so a change of rate never jumps.
    this.idle = { ...IDLE.neutral };
    this.consolidationActive = false;
    this.consolidationPhase = 0;
    this.breathPhase = 0;

    // Turning her around in the wardrobe (item 11). Active while the wardrobe
    // panel is open; `yaw` chases `target`, and both return to 0 on close.
    this.orbit = { active: false, dragging: false, lastX: 0, yaw: 0, target: 0 };

    this.restRotations = new Map(); // bone → THREE.Euler captured at load

    // Called every frame with (dt, time), after the body moves and before the
    // render. The canvas (canvas/canvas.js) places its board here.
    this.frameHooks = new Set();

    this._initThree();
    this._initLights();
    this._initWardrobe();
    this._initOrbit();
    window.addEventListener("resize", () => this._onResize());
    // The stage widens while the board has something on it, which is not a
    // window resize - so watch the container itself too.
    if (window.ResizeObserver) new ResizeObserver(() => this._onResize()).observe(this.container);

    this.currentEmotion = "neutral";
    this.currentActivity = "idle";
    this.ambientMotion = createAmbientMotion();
    this.ambientPose = { balance: 0, nod: 0, resting: 0 };
    this.quietMode = false;
    this.restingTogether = false;
    this._lastExpression = null; // the feed's derived preset, re-applied on swaps
    this.onStatus = () => {}; // overridden by the page for the debug HUD
    this.motionPreference = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)");
  }

  /** The live VRM. Owned by the wardrobe; null while a model is swapping in. */
  get vrm() {
    return this.wardrobe?.vrm ?? null;
  }

  // --- 1. Base rendering & lighting ----------------------------------------

  _initThree() {
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setSize(w, h);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    // MToon is an anime/flat shader. ACES tone mapping crushes and desaturates
    // it; leaving tone mapping off and outputting sRGB keeps the textures
    // reading as the artist authored them, which is the whole point of MToon.
    this.renderer.toneMapping = THREE.NoToneMapping;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();

    // Framed on the head and shoulders — a companion you talk to, not a full
    // body shot. Adjust `camera.position`/`target` for a different crop.
    this.camera = new THREE.PerspectiveCamera(28, w / h, 0.1, 20);
    this.camera.position.set(0, 1.32, 1.35);
    this.cameraTarget = new THREE.Vector3(0, 1.32, 0);
    this.camera.lookAt(this.cameraTarget);
  }

  _initLights() {
    // A key directional light does the shaping; ambient lifts the shadows so
    // MToon does not go muddy. Kept deliberately below 1.5 combined so bright
    // anime textures do not blow out to white.
    // Softer than the 1.15 / 0.65 it was: with tone mapping off, that lit light
    // cloth past white, so a white dress and a pink one read the same (2026-09-28).
    const key = new THREE.DirectionalLight(0xffffff, 0.9);
    key.name = "Kai key";
    key.position.set(1.0, 1.6, 1.4); // front-ish, slightly above and to one side
    this.scene.add(key);

    const rim = new THREE.DirectionalLight(0xdfe8ff, 0.35);
    rim.name = "Kai fill";
    rim.position.set(-1.2, 1.2, -1.0); // cool back-fill, separates from the bg
    this.scene.add(rim);

    this.scene.add(new THREE.AmbientLight(0xffffff, 0.45));

    // A soft floor disc under the feet — grounds the avatar and makes the lit
    // scene obviously 3D before (and if) the VRM loads. Purely cosmetic.
    const shadowCanvas = document.createElement("canvas");
    shadowCanvas.width = shadowCanvas.height = 64;
    const shadowContext = shadowCanvas.getContext("2d");
    const shadowGradient = shadowContext.createRadialGradient(32, 32, 3, 32, 32, 32);
    shadowGradient.addColorStop(0, "rgba(35,27,20,0.32)");
    shadowGradient.addColorStop(0.5, "rgba(35,27,20,0.15)");
    shadowGradient.addColorStop(1, "rgba(35,27,20,0)");
    shadowContext.fillStyle = shadowGradient;
    shadowContext.fillRect(0, 0, 64, 64);
    const disc = new THREE.Mesh(
      new THREE.CircleGeometry(0.48, 32),
      new THREE.MeshBasicMaterial({
        map: new THREE.CanvasTexture(shadowCanvas),
        transparent: true,
        depthWrite: false,
      }),
    );
    disc.rotation.x = -Math.PI / 2;
    disc.position.y = 0.004;
    this.scene.add(disc);
    const footShadows = ['leftFoot','rightFoot'].map(name => {
      const mesh = new THREE.Mesh(new THREE.CircleGeometry(.115,24),
        disc.material.clone());
      mesh.rotation.x = -Math.PI/2; mesh.visible = false;
      this.scene.add(mesh);
      return {name,mesh,point:new THREE.Vector3()};
    });
    this.frameHooks.add(() => {
      for (const {name,mesh,point} of footShadows) {
        const bone = this.vrm?.humanoid?.getRawBoneNode(name);
        mesh.visible = !!bone;
        if (!bone) continue;
        bone.getWorldPosition(point);
        mesh.position.set(point.x,.006,point.z);
        mesh.material.opacity = THREE.MathUtils.clamp(1-(point.y-.095)/.1,0,1);
      }
    });
    this.frameHooks.add(() => {
      const body = this.body?.state;
      if (body) disc.position.set(body.x, 0.004, body.z);
    });
  }

  // The wardrobe does the loading (vertex/joint pruning, VRM0 rotation, shader
  // pre-compile) and the disposal. We only re-bind to each model it hands us.
  _initWardrobe() {
    this.wardrobe = new Wardrobe({
      renderer: this.renderer,
      scene: this.scene,
      camera: this.camera,
      catalog: KAI_CATALOG,
      lookAtTarget: null, // _applyGaze / _onVrmChange decide bones vs lookAt
      swapStrategy: CONFIG.swapStrategy,
      // alpha canvas over a CSS gradient, so name the veil colour (index.html --bg1)
      transition: { ms: 180, color: "#10131a" },
    });
    this.wardrobe.addEventListener("vrmchange", (e) => this._onVrmChange(e.detail));
  }

  async load(characterId = CONFIG.character, variantId = CONFIG.variant) {
    return this.wardrobe.loadCharacter(characterId ?? KAI_CATALOG.defaultCharacter, variantId ?? undefined);
  }

  // Fires once per swap, after the new model is in the scene and before its
  // first frame. Everything Kai "is" right now lives on this object, so the new
  // body just inherits it: same emotion, same blink/breath/saccade timers.
  _onVrmChange({ vrm, previous }) {
    this._captureRestPose(); // bones are still at rest here
    this._applyIdlePose(); // drop the arms out of the T-pose into a relaxed stance

    // Re-target the current emotion against THIS model's expression set, then
    // snap the in-flight weights onto it so there is no ease-in from neutral.
    this.exprTarget = this._buildExprTarget(this._lastExpression);
    const em = vrm.expressionManager;
    if (em) {
      for (const [name, w] of Object.entries(this.exprCurrent)) {
        if (this.hasExpression(name)) em.setValue(name, w);
      }
    }

    // Gaze: eye bones if the model has them, otherwise the shared lookAt target.
    const hasEyeBones = this._bone("leftEye") && this._bone("rightEye");
    if (vrm.lookAt) vrm.lookAt.target = hasEyeBones ? null : this._lookTarget ?? null;

    if (CONFIG.autoFrame && previous.characterId !== this.wardrobe.characterId) {
      this._frameHead();
    }
  }

  // Keep the head-and-shoulders crop when characters differ in height.
  _frameHead() {
    const head = this._bone("head");
    if (!head) return;
    this.vrm.scene.updateMatrixWorld(true);
    // Measured as if she were standing where she started: sitting lowers her
    // head, and framing that lowered head - then lowering the camera again as
    // she sits - put the view on her chest and belly (2026-09-30). body.js
    // adds her motion back every frame.
    const moved = this.body?.offset ?? { y: 0, z: 0 };
    const hy = head.getWorldPosition(new THREE.Vector3()).y - moved.y;
    let y, z;
    if (CONFIG.framing === "full" || CONFIG.framing === "waist") {
      // Measured on Manuka (head at 1.25 m) in both, and scaled by head height
      // so a taller or shorter persona body is framed the same way.
      const full = CONFIG.framing === "full";
      y = hy * (full ? 0.64 : 0.9);
      z = hy * (full ? 2.05 : 1.35);
      this.camera.fov = full ? 36 : 28;
      if (full) {
        // Leave room for hair above the head bone and for feet below the
        // origin. A short landscape stage needs the same angular clearance as
        // a tall portrait stage; CSS pixel height must not decide the crop.
        const halfHeight = Math.max(hy * 1.32 - y, y + hy * 0.06);
        const tangent = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
        z = Math.max(z, halfHeight / tangent);
        // Portrait narrows the horizontal field. Back the camera up just
        // enough for her arms and a small walk without shrinking the stage.
        // Earlier this was sized for nearly the full arm span, which pushed
        // the portrait kiosk camera far back and made Kai feel lost in the
        // scene. Motion bounds keep gestures safe; reserve a little breathing
        // room around her shoulders instead of framing empty space.
        const halfWidth = 0.58;
        const aspect = Math.max(0.35, this.camera.aspect);
        z = Math.max(z, halfWidth / (tangent * aspect));
      }
    } else {
      y = hy + CONFIG.frameOffset;
      z = 1.35;
      this.camera.fov = 28;
    }
    this.camera.updateProjectionMatrix();
    // Where she would be standing; body.js follows her from here.
    this._frameAim = { y, z };
    const follow = CONFIG.framing === "full" ? { y: 0, z: 0 } : { y: moved.y, z: moved.z * 0.6 };
    this.camera.position.set(0, y + follow.y, z + follow.z);
    this.cameraTarget.set(0, y + follow.y, 0);
    this.camera.lookAt(this.cameraTarget);
  }

  /** Switch the camera: "head", "waist" or "full" (her whole body). */
  setFraming(mode) {
    if (!["head", "waist", "full"].includes(mode)) return CONFIG.framing;
    CONFIG.framing = mode;
    if (this.vrm) this._frameHead();
    return mode;
  }

  _captureRestPose() {
    this.restRotations.clear();
    for (const name of ["hips", "spine", "chest", "upperChest", "neck", "head"]) {
      const bone = this._bone(name);
      if (bone) this.restRotations.set(name, bone.rotation.clone());
    }
  }

  // The VRM rest pose is a T-pose - arms straight out to the sides, which reads as
  // "model viewer", not "someone in the room with you". Drop the arms once per
  // model, statically: nothing else in the loop touches the arms, so a single set
  // holds. Verified against Manuka: a positive Z rotation lowers the left arm and
  // a negative Z lowers the right, bringing both down into a relaxed A-pose.
  _applyIdlePose() {
    const rotZ = (name, z) => {
      const bone = this._bone(name);
      if (bone) bone.rotation.z = z;
    };
    rotZ("leftUpperArm", CONFIG.idleArmDown);
    rotZ("rightUpperArm", -CONFIG.idleArmDown);
    rotZ("leftLowerArm", CONFIG.idleElbowBend);
    rotZ("rightLowerArm", -CONFIG.idleElbowBend);
    // A slight resting curl is captured as the gesture layer's per-model base.
    // It never competes with a grip, wave, or a saved outfit.
    const fwd = this.vrm?.meta?.metaVersion === "0" ? -1 : 1;
    for (const side of ["left", "right"]) {
      const sign = side === "right" ? 1 : -1;
      for (const finger of ["Index", "Middle", "Ring", "Little"]) {
        for (const [joint, curl] of [["Proximal", 0.075], ["Intermediate", 0.045]]) {
          const bone = this._bone(side + finger + joint);
          if (bone) bone.rotation.z = fwd * sign * curl;
        }
      }
    }
  }

  _bone(name) {
    return this.vrm?.humanoid?.getNormalizedBoneNode(name) || null;
  }

  hasExpression(name) {
    return !!this.vrm?.expressionManager?.getExpression?.(name);
  }

  // --- 2. Emotion state mapper (the API) -----------------------------------

  // Accepts:
  //   "happy"                              a Kai emotion
  //   "teasing"                            a persona alias
  //   {emotion, activity, expression, gaze} a full /device/stream frame
  setKaiState(state) {
    let emotion, activity, expression, gaze, aliasPose;

    if (typeof state === "string") {
      const resolved = ALIASES[state] ?? state;
      if (typeof resolved === "string") {
        emotion = resolved;
      } else {
        emotion = resolved.emotion;
        activity = resolved.activity;
        aliasPose = resolved.pose; // applied after the pose reset below
      }
    } else if (state && typeof state === "object") {
      emotion = state.emotion;
      activity = state.activity;
      expression = state.expression; // the VRM preset the controller derived
      gaze = state.gaze;
    }

    if (emotion && !STATES[emotion]) {
      // Unknown word: keep the current face rather than blanking it.
      console.warn(`[kai-avatar] unknown emotion "${emotion}", ignoring`);
      emotion = null;
    }

    if (emotion) this.currentEmotion = emotion;
    if (activity) this.currentActivity = activity;
    this.ambientMotion.setState(this.currentActivity, this.currentEmotion);

    // Build the target weight set from the emotion, then let the backend's own
    // derived `expression` preset override if it named one we can render — it
    // is the more specific signal (it already folded in the activity).
    const base = STATES[this.currentEmotion] || STATES.neutral;
    const overlay = ACTIVITY_OVERLAY[this.currentActivity] || {};

    this._lastExpression = expression || null;
    this.exprTarget = this._buildExprTarget(expression);

    // Pose = emotion pose + activity pose overlay.
    this.poseTarget = { tilt: 0, lean: 0, browHint: 0 };
    Object.assign(this.poseTarget, base.pose || {});
    // An alias's own pose (teasing's knowing tilt) replaces the emotion's.
    // It used to be assigned before this reset and silently lost.
    if (aliasPose) Object.assign(this.poseTarget, aliasPose);
    if (overlay.pose) {
      for (const [k, v] of Object.entries(overlay.pose)) {
        this.poseTarget[k] = (this.poseTarget[k] || 0) + v;
      }
    }
    this.gazeDrift = overlay.gazeDrift || 0;

    // Gaze from the feed (radians). Absent → look ahead.
    if (gaze && typeof gaze.yaw === "number") {
      this.gazeBase = { yaw: gaze.yaw, pitch: gaze.pitch || 0 };
    }

    this.onStatus({
      emotion: this.currentEmotion,
      activity: this.currentActivity,
      expression: expression || "(from emotion)",
    });
  }

  // Target weights for the current emotion, limited to what the live model can
  // render. Split out so a model swap can re-run it against the new body.
  _buildExprTarget(expression) {
    const base = STATES[this.currentEmotion] || STATES.neutral;
    const target = {};
    for (const [name, w] of Object.entries(base.expr)) {
      if (this.hasExpression(name)) target[name] = w;
    }
    if (expression && this.hasExpression(expression)) {
      // A single preset the controller chose for this instant; blend it in
      // strongly but keep any emotion weight so excited/confused still read.
      target[expression] = Math.max(target[expression] || 0, 0.9);
    }
    return target;
  }

  // --- 4. Mouth sync ---------------------------------------------------------

  // Call with the current vowel shape as audio plays, and null (or "sil") on
  // silence. `level` is how open, 0..1 - the home page passes the loudness of
  // Kai's actual voice, so the mouth opens with the speech rather than on a
  // timer. One shape is targeted at a time and every shape is lerped, so speech
  // does not chatter and a switch crossfades.
  updateMouthSync(phoneme, level = 0.85) {
    for (const name of Object.values(VISEME)) this.visemeTarget[name] = 0;
    if (!phoneme || phoneme === "sil") return;
    if (typeof phoneme === "object") {
      for (const [key, weight] of Object.entries(phoneme)) {
        const preset = VISEME[String(key).toUpperCase()];
        if (preset && this.hasExpression(preset)) {
          this.visemeTarget[preset] = Math.max(
            0, Math.min(1, Number(weight) * level),
          );
        }
      }
      return;
    }
    const preset = VISEME[String(phoneme).toUpperCase()];
    if (!preset || !this.hasExpression(preset)) return;
    this.visemeTarget[preset] = Math.max(0, Math.min(1, level));
  }

  // --- 3. Client-side idling (autonomy) + the render loop ------------------

  _updateIdleMood(dt) {
    const mood = IDLE[this.currentEmotion] ?? IDLE.neutral;
    for (const key of Object.keys(this.idle)) {
      const target = this.consolidationActive
        ? mood[key] + (CONSOLIDATION_IDLE[key] - mood[key]) * 0.55
        : mood[key];
      this.idle[key] = lerpTowards(this.idle[key], target, CONFIG.idleResponse, dt);
    }
  }

  _updateBreathing(dt = 0) {
    if (!this.vrm) return;
    this.breathPhase += dt * CONFIG.breathRate * this.idle.breath * Math.PI * 2;
    const sway = Math.sin(this.breathPhase) *
      (this.motionPreference?.matches ? 0.2 : this.quietMode ? 0.45 : 1);
    // Spine and chest sway together but the chest a little more, so the breath
    // reads in the shoulders. Applied on top of the captured rest rotation so
    // it never accumulates.
    for (const [name, factor] of [
      ["spine", 0.5],
      ["chest", 1.0],
      ["upperChest", 0.7],
    ]) {
      const bone = this._bone(name);
      const rest = this.restRotations.get(name);
      if (bone && rest) {
        bone.rotation.x = rest.x + sway * CONFIG.breathDepth * this.idle.depth * factor;
      }
    }
  }

  _updatePose(dt) {
    // Head tilt (z) and forward lean (x), plus the browHint squint, chased
    // toward their targets. Applied over the rest pose of neck+head.
    for (const key of ["tilt", "lean", "browHint"]) {
      this.poseCurrent[key] = lerpTowards(
        this.poseCurrent[key],
        this.poseTarget[key],
        CONFIG.poseResponse,
        dt,
      );
    }
    const neck = this._bone("neck");
    const head = this._bone("head");
    const neckRest = this.restRotations.get("neck");
    const headRest = this.restRotations.get("head");
    // Split the tilt/lean across neck and head so it looks articulated, not
    // like the whole skull is on a hinge.
    // The head turns a fraction of the way toward where the eyes are looking, so a
    // glance across the room carries the whole face, not just the eyeballs. Split
    // across neck and head so it reads as articulated rather than a hinge.
    const follow = this.gazeCurrent.yaw * CONFIG.headFollowGaze;
    const lean = this.poseCurrent.lean + this.idle.droop +
      this.ambientPose.nod + this.ambientPose.resting;
    if (neck && neckRest) {
      neck.rotation.z = neckRest.z + this.poseCurrent.tilt * 0.5;
      neck.rotation.x = neckRest.x + lean * 0.5;
      neck.rotation.y = neckRest.y + follow * 0.5;
    }
    if (head && headRest) {
      head.rotation.z = headRest.z + this.poseCurrent.tilt * 0.5;
      head.rotation.x = headRest.x + lean * 0.5;
      head.rotation.y = headRest.y + follow * 0.5;
    }
    // browHint → a partial blink that reads as a squint, but only if the model
    // has no real brow/squint expression already carrying it.
    if (!this.hasExpression("browDown") && !this.hasExpression("squint")) {
      this._squint = this.poseCurrent.browHint * 0.4; // capped so eyes stay open
    } else {
      this._squint = 0;
    }
  }

  _updateBlink(dt) {
    this.blinkT += dt;
    if (this.blinkPhase === "idle" && this.blinkT >= this.blinkNextAt) {
      this.blinkPhase = "closing";
      this.blinkT = 0;
    } else if (this.blinkPhase === "closing") {
      this.blinkWeight = Math.min(1, this.blinkT / CONFIG.blinkDownS);
      if (this.blinkWeight >= 1) {
        this.blinkPhase = "opening";
        this.blinkT = 0;
      }
    } else if (this.blinkPhase === "opening") {
      this.blinkWeight = Math.max(0, 1 - this.blinkT / CONFIG.blinkUpS);
      if (this.blinkWeight <= 0) {
        this.blinkPhase = "idle";
        this.blinkT = 0;
        this.blinkNextAt = randRange(CONFIG.blinkMinS, CONFIG.blinkMaxS);
      }
    }
  }

  _updateSaccades(dt) {
    if (this.motionPreference?.matches || this.quietMode ||
        this.restingTogether || this.currentActivity !== "idle") {
      this.gazeSaccade = { yaw:0, pitch:0 };
      return;
    }
    this.saccadeT += dt;
    if (this.saccadeT >= this.saccadeNextAt) {
      // Jump to a new small offset, biased upward/aside while thinking.
      const amp = CONFIG.saccadeAmp + this.gazeDrift;
      this.gazeSaccade = {
        yaw: randRange(-amp, amp),
        pitch: randRange(-amp, amp) + this.gazeDrift * 0.5,
      };
      this.saccadeT = 0;
      this.saccadeNextAt = randRange(CONFIG.saccadeMinS, CONFIG.saccadeMaxS) * this.idle.saccade;
    }
  }

  // Held balance targets avoid a synchronized, metronomic sway. The current
  // action owns the body while walking, gesturing, or holding a prop.
  _updateIdleBody(dt = 0) {
    const hips = this._bone("hips");
    const rest = this.restRotations.get("hips");
    if (!hips || !rest) return;
    const body = this.body?.state;
    this.ambientPose = this.ambientMotion.update(dt, {
      quiet: this.quietMode,
      reduced: !!this.motionPreference?.matches,
      occupied: !!(body?.walking || body?.gesture || body?.holding),
      resting: this.restingTogether || (body?.sit ?? 0) > 0.1,
    });
    const balance = this.ambientPose.balance * CONFIG.swayAmp * 0.8 * this.idle.sway;
    hips.rotation.z = rest.z + balance;
    hips.rotation.y = rest.y + balance * 0.25;
  }

  // Every few seconds the gaze drifts to a new point in the room, holds, and
  // returns - the thing that most separates "alive" from "screensaver". It only
  // sets a target; _applyGaze lerps to it, so the move is smooth, and the head
  // follows a fraction of the way (see _updatePose) so it is not just the eyes.
  _updateLookAround(dt) {
    if (this.motionPreference?.matches || this.quietMode ||
        this.restingTogether || this.currentActivity !== "idle") {
      this.lookAround = { yaw: 0, pitch: 0 };
      this.lookAroundT = 0;
      return;
    }
    this.lookAroundT += dt;
    if (this._lookingAround) {
      if (this.lookAroundT >= CONFIG.lookAroundHoldS) {
        this.lookAround = { yaw: 0, pitch: 0 };
        this._lookingAround = false;
        this.lookAroundT = 0;
        // Less inclined to look around means longer between looks.
        this.lookAroundNextAt =
          randRange(CONFIG.lookAroundMinS, CONFIG.lookAroundMaxS) / Math.max(this.idle.look, 0.3);
      }
    } else if (this.lookAroundT >= this.lookAroundNextAt) {
      const a = CONFIG.lookAroundAmp * this.idle.look;
      this.lookAround = { yaw: randRange(-a, a), pitch: randRange(-a * 0.4, a * 0.4) };
      this._lookingAround = true;
      this.lookAroundT = 0;
    }
  }

  // Look toward a point on screen: nx,ny in [-1,1] measured from the viewport
  // centre (top-left is -1,-1). Called from a mousemove handler so she tracks the
  // cursor; wins over the idle look-around for a couple of seconds, then drifts on
  // her own again. Pitch is negated because screen-y grows downward.
  lookToward(nx, ny) {
    // In the wardrobe the pointer is turning her, not calling her gaze.
    if (this.orbit.active) return;
    const clamp = (v) => Math.max(-1, Math.min(1, v));
    this.pointerGaze = {
      yaw: clamp(nx) * CONFIG.pointerGazeYaw,
      pitch: clamp(-ny) * CONFIG.pointerGazePitch,
      until: this.time + CONFIG.pointerGazeHoldS,
    };
  }

  // --- Turning her around in the wardrobe (item 11) -------------------------
  //
  // Drag across her to turn her, a full 360 and on round, about her own
  // vertical axis - the camera stays put, so framing, the board beside her and
  // the lights do not move. Only while the wardrobe panel is open (it is where
  // you look at the back of a dress); closing it turns her back to face you.
  // The turn is added to the model's own base rotation, which a VRM 0.x loader
  // may already have set to face the camera.

  setOrbit(active) {
    const o = this.orbit;
    if (o.active === active) return;
    o.active = active;
    o.dragging = false;
    if (active) {
      this.pointerGaze = null; // let the cursor's last glance go
    } else {
      o.target = 0;
      // Never bake a partially rotated wardrobe pose into the 2D layers.
      if (this.presentation?.state.mode === "puppet") o.yaw = 0;
    }
    const canvas = this.renderer.domElement;
    canvas.style.cursor = active ? "grab" : "";
    // Touch: without this a horizontal drag would scroll the page.
    canvas.style.touchAction = active ? "none" : "";
  }

  _initOrbit() {
    const canvas = this.renderer.domElement;
    const o = this.orbit;
    canvas.addEventListener("pointerdown", (e) => {
      if (!o.active) return;
      o.dragging = true;
      o.lastX = e.clientX;
      canvas.setPointerCapture?.(e.pointerId);
      canvas.style.cursor = "grabbing";
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!o.active || !o.dragging) return;
      o.target += (e.clientX - o.lastX) * CONFIG.orbitSpeed;
      o.lastX = e.clientX;
    });
    const release = (e) => {
      if (!o.dragging) return;
      o.dragging = false;
      canvas.releasePointerCapture?.(e.pointerId);
      canvas.style.cursor = o.active ? "grab" : "";
    };
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
    // Double-click: face me again, without closing the wardrobe.
    canvas.addEventListener("dblclick", () => {
      if (o.active) o.target = Math.round(o.yaw / (Math.PI * 2)) * Math.PI * 2;
    });
  }

  _applyOrbit(dt) {
    const o = this.orbit;
    const root = this.vrm?.scene;
    if (!root) return;
    if (!o.active && o.target === 0 && o.yaw !== 0) {
      // Home by the short way round: fold whole turns out first.
      o.yaw = Math.atan2(Math.sin(o.yaw), Math.cos(o.yaw));
    }
    const response = o.active ? CONFIG.orbitResponse : CONFIG.orbitReturn;
    o.yaw = lerpTowards(o.yaw, o.target, response, dt);
    if (!o.active && Math.abs(o.yaw) < 1e-4) o.yaw = 0;
    root.userData.orbitBase ??= root.rotation.y;
    root.rotation.y = root.userData.orbitBase + o.yaw + (this.body?.yaw ?? 0);
  }

  _applyGaze(dt) {
    // The cursor, while it is fresh, overrides the autonomous look-around.
    let wanderYaw = this.lookAround.yaw;
    let wanderPitch = this.lookAround.pitch;
    if (this.pointerGaze && this.time < this.pointerGaze.until) {
      wanderYaw = this.pointerGaze.yaw;
      wanderPitch = this.pointerGaze.pitch;
    } else if (this.consolidationActive) {
      // A slow, thoughtful glance down and back up, distinct from ordinary
      // room-scanning idle. The mood feed still owns the base gaze.
      const focus = Math.sin(this.consolidationPhase * 0.42);
      wanderYaw += Math.sin(this.consolidationPhase * 0.19) * 0.035;
      wanderPitch += -0.07 * Math.max(0, focus);
    }
    const targetYaw = this.gazeBase.yaw + this.gazeSaccade.yaw + wanderYaw;
    const targetPitch = this.gazeBase.pitch + this.gazeSaccade.pitch + wanderPitch;
    this.gazeCurrent.yaw = lerpTowards(
      this.gazeCurrent.yaw,
      targetYaw,
      CONFIG.gazeResponse,
      dt,
    );
    this.gazeCurrent.pitch = lerpTowards(
      this.gazeCurrent.pitch,
      targetPitch,
      CONFIG.gazeResponse,
      dt,
    );

    // Prefer the eye bones the spec asked for; fall back to VRM lookAt (many
    // models have no eye bones and drive the eyes through lookAt instead).
    const le = this._bone("leftEye");
    const re = this._bone("rightEye");
    if (le && re) {
      le.rotation.x = re.rotation.x = -this.gazeCurrent.pitch;
      le.rotation.y = re.rotation.y = this.gazeCurrent.yaw;
    } else if (this.vrm?.lookAt) {
      if (!this._lookTarget) {
        this._lookTarget = new THREE.Object3D();
        this.scene.add(this._lookTarget);
        this.vrm.lookAt.target = this._lookTarget;
      }
      // Place a target a metre out, offset by the gaze angles.
      this._lookTarget.position.set(
        this.camera.position.x + Math.sin(this.gazeCurrent.yaw),
        this.camera.position.y + Math.sin(this.gazeCurrent.pitch),
        this.camera.position.z,
      );
    }
  }

  setConsolidationStatus(status) {
    const active = Boolean(status?.active);
    if (this.consolidationActive === active) return;
    this.consolidationActive = active;
    if (active) this.consolidationPhase = 0;
  }

  _applyExpressions(dt) {
    const em = this.vrm?.expressionManager;
    if (!em) return;

    // Chase every target weight; also chase any currently-set expression that
    // has dropped out of the target set back down to zero.
    const names = new Set([
      ...Object.keys(this.exprCurrent),
      ...Object.keys(this.exprTarget),
    ]);
    for (const name of names) {
      const target = Math.min(1,(this.exprTarget[name] || 0)*(this.presentation?.express ?? 1));
      const now = this.exprCurrent[name] || 0;
      const next = lerpTowards(now, target, CONFIG.expressionResponse, dt);
      this.exprCurrent[name] = next;
      if (this.hasExpression(name)) em.setValue(name, next);
    }

    // Mouth shapes, each on its own channel and faster than the face: speech
    // syllables are ~100-200 ms, and at the face's rate the mouth would still
    // be opening when the syllable ended.
    for (const name of Object.values(VISEME)) {
      const next = lerpTowards(
        this.visemeCurrent[name] || 0,
        this.visemeTarget[name] || 0,
        CONFIG.mouthResponse,
        dt,
      );
      this.visemeCurrent[name] = next;
      if (this.hasExpression(name)) em.setValue(name, next);
    }

    // Blink and the squint-hint are layered last so they always win over a
    // resting-face weight on the same lids.
    if (this.hasExpression(P.Blink)) {
      const lid = Math.max(this.blinkWeight, this._squint || 0);
      em.setValue(P.Blink, lid);
    }
  }

  animate() {
    const dt = Math.min(this.clock.getDelta(), 0.05); // clamp: tab-switch spikes
    this.time += dt;
    if (this.consolidationActive) this.consolidationPhase += dt;

    if (this.vrm) {
      this._updateIdleMood(dt);
      this._updateBreathing(dt);
      this._updateIdleBody(dt);
      this._updatePose(dt);
      this._updateBlink(dt);
      this._updateSaccades(dt);
      this._updateLookAround(dt);
      this._applyGaze(dt);
      this._applyExpressions(dt);
      // Walking, sitting and being patted (body.js): added to the idle pose
      // set above, and before the orbit so her walking turn rides with it.
      this.body?.update(dt);
      this._applyOrbit(dt);
      const restore = this.presentation?.pose(dt);
      this.vrm.update(dt); // MUST come after we set weights/bones
      restore?.();
    }
    for (const hook of this.frameHooks) {
      try {
        hook(dt, this.time);
      } catch (e) {
        // A broken add-on loses its frame, never the face's.
        console.warn("[kai-avatar] frame hook failed; removing it", e);
        this.frameHooks.delete(hook);
      }
    }
    if (!this.presentation?.draw()) this.renderer.render(this.scene, this.camera);
    requestAnimationFrame(() => this.animate());
  }

  _onResize() {
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
    if (this.vrm && CONFIG.framing === "full") this._frameHead();
  }
}

// ---------------------------------------------------------------------------
// WebSocket telemetry — controller state and memory-worker progress.
// ---------------------------------------------------------------------------

function connectFeed(avatar, url = CONFIG.feedUrl, onConn = () => {}) {
  let socket;
  let fallback;
  let retryTimer = null;
  let retryScheduled = false;
  let closed = false;
  let backoff = 2000; // grows to a ceiling so a missing endpoint does not flood
  let warned = false;
  let fallbackLive = false;
  const MAX_BACKOFF = 30000;

  const applyFrame = (frame) => {
    if (!frame || typeof frame !== "object") return;
    if (typeof frame.audio_output_enabled === "boolean") {
      window.dispatchEvent(
        new CustomEvent("kai-audio-output", { detail: { enabled: frame.audio_output_enabled } }),
      );
    }
    if (typeof frame.audio_input_enabled === "boolean") {
      window.dispatchEvent(
        new CustomEvent("kai-audio-input", { detail: { enabled: frame.audio_input_enabled } }),
      );
    }
    if (Number.isInteger(frame.display_dimming_percent)) {
      window.dispatchEvent(
        new CustomEvent("kai-display-dimming", { detail: frame.display_dimming_percent }),
      );
    }
    if (typeof frame.type === "string" && frame.type.startsWith("wardrobe.")) {
      window.KaiWardrobe?.dispatch(frame).then((ack) => {
        if (!ack.ok) console.warn("[kai-avatar] wardrobe:", ack.error, frame);
      });
      return;
    }
    avatar.setKaiState(frame);
    if (typeof frame.persona === "string") {
      window.dispatchEvent(new CustomEvent("kai-persona", { detail: frame.persona }));
    }
    if (typeof frame.canvas === "number") {
      window.dispatchEvent(new CustomEvent("kai-canvas", { detail: frame.canvas }));
    }
    if (typeof frame.said === "number") {
      window.dispatchEvent(new CustomEvent("kai-said", { detail: frame.said }));
    }
    if (typeof frame.moved === "number") {
      window.dispatchEvent(
        new CustomEvent("kai-motion", { detail: { motion: frame.motion, moved: frame.moved } }),
      );
    }
  };

  const startFallback = () => {
    if (closed || fallback) return;
    const target = new URL(url, window.location.href);
    target.protocol = target.protocol === "wss:" ? "https:" : "http:";
    target.pathname = target.pathname.replace(/\/ws\/?$/, "/stream");
    fallback = new EventSource(target);
    fallback.addEventListener("state", (ev) => {
      try { applyFrame(JSON.parse(ev.data)); fallbackLive = true; onConn(true); } catch (e) {
        console.warn("[kai-avatar] bad fallback state frame", e);
      }
    });
    fallback.addEventListener("heartbeat", () => { fallbackLive = true; onConn(true); });
    fallback.onerror = () => {
      fallbackLive = false;
      onConn(false);
      if (!warned) {
        console.warn(`[kai-avatar] ${url} telemetry unavailable on WebSocket and SSE; retrying.`);
        warned = true;
      }
    };
  };

  const open = () => {
    if (closed) return;
    retryScheduled = false;
    retryTimer = null;
    const target = new URL(url, window.location.href);
    target.pathname = target.pathname.replace(/\/stream\/?$/, "/ws");
    target.protocol = target.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(target);
    socket.onopen = () => {
      backoff = 2000; // reset once we are actually connected
      warned = false;
      retryScheduled = false;
      if (fallback) { fallback.close(); fallback = null; fallbackLive = false; }
      onConn(true);
    };
    socket.onmessage = (ev) => {
      try {
        const message = JSON.parse(ev.data);
        onConn(true); // Each received frame refreshes connection evidence, including heartbeats.
        if (message?.type === "heartbeat") return;
        if (message?.type === "speech_interrupt") {
          window.dispatchEvent(new CustomEvent("kai-speech-interrupt", { detail: message }));
          return;
        }
        if (message?.type === "briefing") {
          window.dispatchEvent(new CustomEvent("kai-proactive-briefing", { detail: message }));
          return;
        }
        if (message?.type === "telemetry") {
          window.dispatchEvent(
            new CustomEvent("kai-consolidation", { detail: message.memory_consolidation }),
          );
          window.dispatchEvent(new CustomEvent("kai-fleet-metrics", { detail: message.fleet }));
        }
        applyFrame(message?.type === "telemetry" ? message.device : message);
      } catch (e) {
        console.warn("[kai-avatar] bad frame", e);
      }
    };
    socket.onerror = () => {
      if (!fallbackLive) onConn(false);
      // Browsers normally follow an error with close, but explicitly closing
      // makes the retry path deterministic across implementations.
      socket?.close();
    };
    socket.onclose = () => {
      if (!fallbackLive) onConn(false);
      window.dispatchEvent(new CustomEvent("kai-consolidation", { detail: { active: false } }));
      startFallback(); // retain device updates through the compatible SSE bus
      if (!closed && !retryScheduled) {
        retryScheduled = true;
        retryTimer = setTimeout(open, backoff);
      }
      backoff = Math.min(backoff * 1.8, MAX_BACKOFF); // the dorm wifi flaps
    };
  };
  open();
  return () => {
    closed = true;
    if (retryTimer !== null) clearTimeout(retryTimer);
    if (fallback) fallback.close();
    if (socket) socket.close();
  };
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

// What she was wearing last time, per browser: a convenience, so it tolerates
// storage being unavailable and a remembered set that no longer exists.
function rememberOutfit(outfits, forced) {
  const KEY = "kai.outfit";
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem(KEY) || "null");
  } catch {}
  const save = () => {
    try {
      localStorage.setItem(KEY, JSON.stringify(outfits.getState()));
    } catch {}
  };
  const listen = () => {
    for (const type of ["setchange", "partchange", "extrachange"]) outfits.addEventListener(type, save);
  };
  const setId = forced || saved?.setId;
  const restoreSet =
    setId && setId !== "uniform"
      ? outfits.select(setId, forced ? undefined : saved?.variantId).then(() => {
          if (!forced) for (const [id, on] of Object.entries(saved?.parts ?? {})) outfits.togglePart(id, on);
        })
      : Promise.resolve();
  return restoreSet
    .catch(() => {})
    .then(() =>
      // Accessories too (a hairstyle, earrings), each in its remembered colour.
      Promise.all(
        Object.entries(saved?.extras ?? {}).map(([id, variantId]) => outfits.wearExtra(id, variantId).catch(() => {})),
      ),
    )
    .finally(listen);
}

export async function boot({ container, feed = true, onStatus, onError,
  onLoadProgress, hudContainer, framing }) {
  if (framing) CONFIG.framing = framing;
  const avatar = new Avatar(container);
  if (onLoadProgress) {
    avatar.wardrobe.addEventListener("loadstart", () => onLoadProgress("start", null));
    avatar.wardrobe.addEventListener("progress", (event) =>
      onLoadProgress("progress", event.detail.ratio));
    avatar.wardrobe.addEventListener("vrmchange", () => onLoadProgress("ready", 1));
  }
  avatar.quietMode = window.KaiQuietMode === true;
  avatar.restingTogether = window.KaiRestingTogether === true;
  window.addEventListener("kai-quiet-mode", (event) => {
    avatar.quietMode = event.detail?.enabled === true;
  });
  window.addEventListener("kai-rest-mode", (event) => {
    avatar.restingTogether = event.detail?.enabled === true;
  });
  window.addEventListener("kai-consolidation", (event) => avatar.setConsolidationStatus(event.detail));
  window.addEventListener("kai-audio-output", (event) => {
    window.KaiAudioOutputEnabled = Boolean(event.detail?.enabled);
  });
  window.addEventListener("kai-display-dimming", (event) => {
    window.KaiDisplayDimmingPercent = Number(event.detail);
  });
  if (onStatus) avatar.onStatus = onStatus;
  avatar.animate(); // render immediately (empty scene) so failures are visible

  // Expose the API the prompt asked for.
  window.setKaiState = (s) => avatar.setKaiState(s);
  window.updateMouthSync = (p, level) => avatar.updateMouthSync(p, level);
  window.KaiAvatar = avatar;

  // Outfit sets: whole costumes converted from the Booth packs, worn over the
  // one body. Listed in sets/index.json next to the models (the converter
  // writes it), so a new costume needs no code change.
  const character = KAI_CATALOG.characters[KAI_CATALOG.defaultCharacter];
  avatar.outfits = character?.sets
    ? new OutfitSets(avatar.wardrobe, {
        indexUrl: KAI_CATALOG.basePath + character.sets.index,
        builtin: character.sets.builtin,
      })
    : null;

  // Wardrobe API + HUD. `setMood` routes into Kai's own emotion mapper, so
  // "wardrobe.setMood" and a feed frame mean the same thing.
  window.KaiWardrobe = createWardrobeAPI(avatar.wardrobe, {
    outfits: avatar.outfits,
    expressionDriver: {
      get mood() {
        return avatar.currentEmotion;
      },
      setMood: (mood) => avatar.setKaiState(mood),
    },
  });
  createWardrobeHUD(window.KaiWardrobe, avatar.wardrobe, hudContainer ? { container: hudContainer } : {});

  const params = new URLSearchParams(location.search);
  // Let the room arrive while the large character model is still loading.
  // The canvas needs the renderer and wardrobe HUD, but not a mounted VRM.
  if (params.get("canvas") !== "off") {
    import("./canvas/canvas.js")
      .then(({ createCanvas }) => {
        window.KaiCanvas = createCanvas({ avatar });
        window.KaiCanvas.mount((hudContainer ?? document.body).querySelector(".kai-hud"));
        window.dispatchEvent(new CustomEvent("kai-canvas-ready"));
      })
      .catch((e) => {
        console.warn("[kai-avatar] canvas unavailable", e);
        window.dispatchEvent(new CustomEvent("kai-canvas-unavailable"));
      });
  } else {
    window.dispatchEvent(new CustomEvent("kai-canvas-unavailable"));
  }

  // Open wardrobe = turn her around by dragging (item 11). The panel says
  // open or closed with its `collapsed` class, so watch that rather than
  // teach the panel about the avatar.
  const hud = (hudContainer ?? document.body).querySelector(".kai-hud");
  if (hud) {
    // The dock stays expanded when its tab or the settings sheet closes.
    const sync = () => avatar.setOrbit(!hud.classList.contains("collapsed") && !hud.closest("[hidden]"));
    const observer = new MutationObserver(sync);
    observer.observe(hud, { attributes: true, attributeFilter: ["class", "hidden"] });
    for (let parent = hud.parentElement; parent; parent = parent.parentElement) {
      observer.observe(parent, { attributes: true, attributeFilter: ["hidden"] });
    }
    sync();
  }

  if (["head", "waist", "full"].includes(params.get("framing"))) CONFIG.framing = params.get("framing");
  try {
    await avatar.load(params.get("character") ?? CONFIG.character, params.get("variant") ?? CONFIG.variant);
  } catch (e) {
    console.error("[kai-avatar] failed to load avatar", e);
    if (onError) onError(e);
    // Leave the lit empty scene up; the HUD shows the error.
  }
  if (avatar.outfits && avatar.vrm) await rememberOutfit(avatar.outfits, params.get("set"));

  // A saved look per outfit set (wardrobe/presets.js): "Save look" in the panel.
  if (avatar.outfits) {
    window.KaiPresets = createPresets({ api: window.KaiWardrobe, outfits: avatar.outfits });
    window.KaiPresets.mount((hudContainer ?? document.body).querySelector(".kai-hud"));
  }

  // Persona packages: cards at the top of the wardrobe, and the body that
  // follows whoever is speaking. After the first load, so a restored persona's
  // model replaces Kai's rather than racing it. `onKaiPersona` is the page's:
  // it adopts the switch's fresh conversation and says the greeting.
  window.KaiPersonas = createPersonas({
    avatar,
    catalog: avatar.wardrobe.catalog,
    onSwap: (swap) => window.onKaiPersona && window.onKaiPersona(swap),
  });
  window.KaiPersonas.mount((hudContainer ?? document.body).querySelector(".kai-hud"));

  // Her body (Phase 6): a pat on the head, walking, sitting. See body.js.
  avatar.body = createBody({ avatar, config: CONFIG });
  window.KaiBody = avatar.body;
  avatar.body.mount((hudContainer ?? document.body).querySelector(".kai-hud"));
  const panel = document.getElementById("settings-voice");
  if (panel && avatar.vrm) {
    import("./presentation.js").then(({ installPresentation }) => {
      window.KaiPresentation = avatar.presentation = installPresentation(avatar, panel);
    }).catch(error => console.warn("Using Classic", error));
  }

  if (feed) {
    window.KaiFeed = connectFeed(
      avatar,
      CONFIG.feedUrl,
      (ok) => onStatus && onStatus({ connected: ok }),
    );
  }

  // Follow the cursor: on a page with a mouse she looks toward where you are (so a
  // glance goes to the chat when you move there). Throttled; on a touch kiosk with
  // no mouse it simply never fires, leaving the autonomous look-around in charge.
  let lastLook = 0;
  window.addEventListener("mousemove", (e) => {
    if(e.target?.closest?.(".kai-views .habits"))return;
    const now = performance.now();
    if (now - lastLook < 60) return;
    lastLook = now;
    avatar.lookToward(
      (e.clientX / window.innerWidth) * 2 - 1,
      (e.clientY / window.innerHeight) * 2 - 1,
    );
  });

  return avatar;
}

export { CONFIG, STATES, ALIASES, VISEME };
