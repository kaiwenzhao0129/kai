// scenes.js - what stands behind the avatar (Track B, kai/canvas SCENES).
//
// Built from a handful of primitives with unlit materials: the backdrop is
// scenery, so it should not change colour when the key light does, and flat
// colour sits well beside MToon's anime shading. Nothing here is loaded over the
// network, except the optional Cozy GLB, which falls back to procedural Room.
//
// The camera frames head and shoulders (kai-avatar.js: y 1.32, z 1.35, fov 28),
// so everything is placed for that crop: a wall ~3 m away fills the frame, and a
// window or the moon sits beside the head rather than behind it.

import * as THREE from "three";
import { roomHour } from "../room-info.js";
import { loadRoomAsset } from "./room-asset.js";

const WALL_Z = -1.6;

function gradientTexture(stops, { stars = 0, width = 8, height = 256 } = {}) {
  const c = document.createElement("canvas");
  c.width = stars ? 256 : width;
  c.height = height;
  const ctx = c.getContext("2d");
  const g = ctx.createLinearGradient(0, 0, 0, c.height);
  stops.forEach((color, i) => g.addColorStop(i / (stops.length - 1), color));
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, c.width, c.height);
  for (let i = 0; i < stars; i++) {
    ctx.fillStyle = `rgba(255,255,255,${0.4 + Math.random() * 0.6})`;
    ctx.fillRect(Math.random() * c.width, Math.random() * c.height * 0.8, 1.5, 1.5);
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function glowTexture(color) {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d");
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, color);
  g.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

const flat = (color, extra = {}) => new THREE.MeshBasicMaterial({ color, ...extra });

function box(w, h, d, color, x, y, z) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), flat(color));
  m.position.set(x, y, z);
  return m;
}

// The window's sky follows the time of day where the page is open: a room whose
// window shows noon at midnight reads as a picture of a room.
function skyNow(hour = roomHour()) {
  if (hour >= 7 && hour < 17) return { stops: ["#7fb8f5", "#d9ecff"], stars: 0 };
  if (hour >= 17 && hour < 20) return { stops: ["#5b4b8a", "#f08a5d", "#ffc58a"], stars: 0 };
  if (hour >= 5 && hour < 7) return { stops: ["#6a7fc0", "#f6b6a0"], stars: 0 };
  return { stops: ["#0b1026", "#24346b"], stars: 40 };
}

function room() {
  const g = new THREE.Group();
  // A gentle wall gradient and close-valued wainscot keep the room layered
  // without a hard horizon running through Kai's legs.
  const wall = new THREE.Mesh(new THREE.PlaneGeometry(8, 5),
    new THREE.MeshBasicMaterial({ map: gradientTexture(["#f4ecdf", "#d9cdb7"]) }));
  wall.position.set(0, 1.9, WALL_Z);
  g.add(wall);
  const lower = new THREE.Mesh(new THREE.PlaneGeometry(8, 1.0), flat("#c9bba4"));
  lower.position.set(0, 0.5, WALL_Z + 0.005);
  g.add(lower);
  g.add(box(8, 0.025, 0.04, "#e4d8c3", 0, 1.0, WALL_Z + 0.02));

  // The window, to the avatar's left (screen right), with today's sky in it.
  const sky = skyNow();
  const pane = new THREE.Mesh(
    new THREE.PlaneGeometry(0.56, 0.7),
    new THREE.MeshBasicMaterial({ map: gradientTexture(sky.stops, { stars: sky.stars }) }),
  );
  pane.position.set(0.5, 1.55, WALL_Z + 0.01);
  g.add(pane);
  const frame = "#f7f2ea";
  g.add(box(0.64, 0.04, 0.04, frame, 0.5, 1.92, WALL_Z + 0.02));
  g.add(box(0.64, 0.05, 0.08, frame, 0.5, 1.18, WALL_Z + 0.03)); // the sill
  g.add(box(0.04, 0.74, 0.04, frame, 0.2, 1.55, WALL_Z + 0.02));
  g.add(box(0.04, 0.74, 0.04, frame, 0.8, 1.55, WALL_Z + 0.02));
  g.add(box(0.025, 0.7, 0.03, frame, 0.5, 1.55, WALL_Z + 0.02));
  g.add(box(0.56, 0.02, 0.03, frame, 0.5, 1.57, WALL_Z + 0.02));

  // A shelf on the other side: three books and a plant.
  g.add(box(0.5, 0.03, 0.16, "#8a6a4a", -0.52, 1.3, WALL_Z + 0.08));
  const books = [["#c9544d", 0.05, 0.2], ["#4d7cc9", 0.04, 0.17], ["#5fa36b", 0.06, 0.22]];
  let x = -0.72;
  for (const [color, w, h] of books) {
    g.add(box(w, h, 0.12, color, x, 1.315 + h / 2, WALL_Z + 0.08));
    x += w + 0.012;
  }
  const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.035, 0.08, 16), flat("#d98b5f"));
  pot.position.set(-0.36, 1.355, WALL_Z + 0.08);
  g.add(pot);
  for (const [dx, dy, r] of [[0, 0.07, 0.05], [-0.03, 0.1, 0.035], [0.03, 0.11, 0.04]]) {
    const leaf = new THREE.Mesh(new THREE.SphereGeometry(r, 12, 8), flat("#4f9a5c"));
    leaf.position.set(-0.36 + dx, 1.355 + dy, WALL_Z + 0.08);
    g.add(leaf);
  }
  // Full-body depth: distant window, middle-ground furniture, and a floor.
  // Keep the central standing/walking area clear; no extra lights or shadows.
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(8, 6), flat("#c8b99f"));
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(0, -0.012, -0.8);
  g.add(floor);
  for (let i = -5; i <= 5; i++) {
    g.add(box(0.008, 0.002, 6, "#baaa91", i * 0.48, -0.01, -0.8));
  }
  const rug = new THREE.Mesh(new THREE.CircleGeometry(0.82, 40), flat("#8bafa0"));
  rug.rotation.x = -Math.PI / 2;
  rug.scale.set(1.6, 0.75, 1);
  rug.position.set(0, -0.006, -0.45);
  g.add(rug);
  g.add(box(0.55, 0.4, 0.3, "#927052", -0.87, 0.3, -1.05));
  g.add(box(0.59, 0.035, 0.34, "#d7bb91", -0.87, 0.52, -1.05));
  for (const dx of [-0.2, 0.2]) {
    g.add(box(0.045, 0.12, 0.045, "#72513c", -0.87 + dx, 0.06, -0.96));
  }
  g.add(box(0.18, 0.025, 0.13, "#546e66", -0.94, 0.55, -1.02));
  g.add(box(0.15, 0.02, 0.12, "#c39865", -0.93, 0.575, -1.02));
  const lamp = new THREE.Mesh(new THREE.ConeGeometry(0.12, 0.15, 12), flat("#f6ddaa"));
  lamp.position.set(-0.73, 0.76, -1.08);
  g.add(lamp, box(0.018, 0.16, 0.018, "#9c815c", -0.73, 0.62, -1.08));
  const curtains = [-1, 1].map((side) => {
    const curtain = box(0.13, 0.8, 0.035, "#87a998", 0.5 + side * 0.36, 1.55, -1.49);
    g.add(curtain);
    return curtain;
  });
  const planter = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.08, 0.2, 12), flat("#bf8769"));
  planter.position.set(0.95, 0.1, -0.9);
  const foliage = new THREE.Group();
  foliage.position.set(0.95, 0.22, -0.9);
  for (let i = 0; i < 5; i++) {
    const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.12, 8, 6), flat(i % 2 ? "#547e62" : "#719676"));
    leaf.scale.set(0.55, 1.6, 0.7);
    leaf.position.set(Math.sin(i * 2.4) * 0.11, 0.15 + i * 0.025, Math.cos(i * 2.4) * 0.07);
    leaf.rotation.z = Math.sin(i * 2.4) * 0.5;
    foliage.add(leaf);
  }
  g.add(planter, foliage);
  return { group: g, tick(t) {
    curtains.forEach((curtain, i) => { curtain.rotation.z = Math.sin(t * 0.45 + i) * 0.009; });
    foliage.rotation.z = Math.sin(t * 0.35) * 0.012;
  } };
}

function night() {
  const g = new THREE.Group();
  const sky = new THREE.Mesh(
    new THREE.PlaneGeometry(10, 6),
    new THREE.MeshBasicMaterial({ map: gradientTexture(["#070a1c", "#121a3d", "#26305e"]) }),
  );
  sky.position.set(0, 1.8, -3);
  g.add(sky);

  // Stars: one Points object, twinkling by opacity - one draw call.
  const count = 260;
  const positions = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    positions[i * 3] = (Math.random() - 0.5) * 6;
    positions[i * 3 + 1] = 0.9 + Math.random() * 2.2;
    positions[i * 3 + 2] = -2.9;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  const stars = new THREE.Points(
    geometry,
    new THREE.PointsMaterial({ color: "#ffffff", size: 0.012, transparent: true, opacity: 0.9 }),
  );
  g.add(stars);

  // The moon above the avatar's shoulder, with a soft glow.
  const glow = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: glowTexture("rgba(255,244,214,0.55)"),
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }),
  );
  glow.scale.set(0.75, 0.75, 1);
  glow.position.set(0.62, 1.86, -2.85);
  g.add(glow);
  const moon = new THREE.Mesh(new THREE.CircleGeometry(0.13, 48), flat("#f6f0d6"));
  moon.position.set(0.62, 1.86, -2.8);
  g.add(moon);

  // Hills along the bottom of the crop, so the sky has a horizon.
  const hills = new THREE.Shape();
  hills.moveTo(-4, 0);
  for (let i = 0; i <= 16; i++) {
    const hx = -4 + i * 0.5;
    hills.lineTo(hx, 0.95 + Math.sin(i * 1.3) * 0.08 + Math.sin(i * 0.6) * 0.06);
  }
  hills.lineTo(4, 0);
  const ridge = new THREE.Mesh(new THREE.ShapeGeometry(hills), flat("#0d1330"));
  ridge.position.z = -2.7;
  g.add(ridge);

  return {
    group: g,
    tick(t) {
      stars.material.opacity = 0.75 + Math.sin(t * 1.7) * 0.15;
    },
  };
}

// A horizon line of hills, shared by the outdoor scenes.
function ridgeLine(color, z, base, wobble, seed = 0) {
  const shape = new THREE.Shape();
  shape.moveTo(-4, 0);
  for (let i = 0; i <= 16; i++) {
    const hx = -4 + i * 0.5;
    shape.lineTo(hx, base + Math.sin(i * 1.3 + seed) * wobble + Math.sin(i * 0.6 + seed * 2) * wobble * 0.7);
  }
  shape.lineTo(4, 0);
  const ridge = new THREE.Mesh(new THREE.ShapeGeometry(shape), flat(color));
  ridge.position.z = z;
  return ridge;
}

function skyPlane(stops, z = -3) {
  const sky = new THREE.Mesh(
    new THREE.PlaneGeometry(10, 6),
    new THREE.MeshBasicMaterial({ map: gradientTexture(stops) }),
  );
  sky.position.set(0, 1.8, z);
  return sky;
}

function glowSprite(color, size, x, y, z) {
  const glow = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: glowTexture(color),
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }),
  );
  glow.scale.set(size, size, 1);
  glow.position.set(x, y, z);
  return glow;
}

// Evening: a low sun going down behind two ranges of hills.
function sunset() {
  const g = new THREE.Group();
  g.add(skyPlane(["#3d2f6b", "#a8527a", "#f08a5d", "#ffd59a"]));
  const glow = glowSprite("rgba(255,214,150,0.7)", 1.5, -0.55, 1.22, -2.9);
  g.add(glow);
  const sun = new THREE.Mesh(new THREE.CircleGeometry(0.2, 48), flat("#fff1c9"));
  sun.position.set(-0.55, 1.22, -2.85);
  g.add(sun);
  g.add(ridgeLine("#7a4a73", -2.75, 1.12, 0.07, 1.5));
  g.add(ridgeLine("#3a2547", -2.65, 0.98, 0.09, 0.2));
  return {
    group: g,
    tick(t) {
      glow.material.opacity = (glow.material.userData.full ?? 1) * (0.85 + Math.sin(t * 0.6) * 0.1);
    },
  };
}

// Spring: a pale sky, a dark branch, and petals coming down past her.
function sakura() {
  const g = new THREE.Group();
  g.add(skyPlane(["#bfe3ff", "#ffe4ee", "#ffd0e0"]));
  g.add(ridgeLine("#e9a9c0", -2.7, 1.0, 0.06, 0.8));
  // A branch in from the top corner, with blossom along it.
  const branch = box(1.5, 0.035, 0.02, "#5a3a33", 0.62, 1.8, -2.4);
  branch.rotation.z = -0.22;
  g.add(branch);
  for (let i = 0; i < 26; i++) {
    const puff = new THREE.Mesh(
      new THREE.CircleGeometry(0.05 + Math.random() * 0.06, 12),
      flat(i % 3 ? "#ffc1d6" : "#ffe3ec"),
    );
    const along = Math.random() * 1.4 - 0.1;
    puff.position.set(-0.05 + along, 1.95 - along * 0.22 + (Math.random() - 0.5) * 0.2, -2.38 + Math.random() * 0.02);
    g.add(puff);
  }
  const count = 70;
  const positions = new Float32Array(count * 3);
  const speeds = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    positions[i * 3] = (Math.random() - 0.5) * 3.2;
    positions[i * 3 + 1] = 0.7 + Math.random() * 1.9;
    positions[i * 3 + 2] = -2.3 + Math.random() * 1.0;
    speeds[i] = 0.06 + Math.random() * 0.08;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  const petals = new THREE.Points(
    geometry,
    new THREE.PointsMaterial({ color: "#ffb7d0", size: 0.022, transparent: true, opacity: 0.95 }),
  );
  g.add(petals);
  let last = 0;
  return {
    group: g,
    tick(t) {
      const dt = Math.min(0.05, Math.max(0, t - last));
      last = t;
      const p = geometry.attributes.position;
      for (let i = 0; i < count; i++) {
        let y = p.getY(i) - speeds[i] * dt;
        let x = p.getX(i) + Math.sin(t * 0.8 + i) * 0.0009;
        if (y < 0.7) {
          y = 2.6;
          x = (Math.random() - 0.5) * 3.2;
        }
        p.setXY(i, x, y);
      }
      p.needsUpdate = true;
    },
  };
}

// Afternoon by the water: sky, a band of sea with light on it, and sand.
function seaside() {
  const g = new THREE.Group();
  g.add(skyPlane(["#4aa3e8", "#9ed3f7", "#e8f6ff"]));
  g.add(glowSprite("rgba(255,255,235,0.6)", 1.1, 0.7, 2.0, -2.9));
  for (const [x, y, s] of [[-0.75, 1.95, 0.5], [-0.45, 2.02, 0.36], [0.95, 1.7, 0.42]]) {
    g.add(glowSprite("rgba(255,255,255,0.85)", s, x, y, -2.8));
  }
  const sea = new THREE.Mesh(
    new THREE.PlaneGeometry(10, 0.55),
    new THREE.MeshBasicMaterial({ map: gradientTexture(["#2f86c9", "#56b6d8"]) }),
  );
  sea.position.set(0, 1.12, -2.7);
  g.add(sea);
  const glints = [];
  for (let i = 0; i < 14; i++) {
    const glint = box(0.1 + Math.random() * 0.16, 0.008, 0.001, "#e9fbff",
      (Math.random() - 0.5) * 3, 0.95 + Math.random() * 0.38, -2.68);
    glint.material.transparent = true;
    glints.push(glint);
    g.add(glint);
  }
  const sand = new THREE.Mesh(new THREE.PlaneGeometry(10, 1.0), flat("#f1dcb0"));
  sand.position.set(0, 0.36, -2.66);
  g.add(sand);
  return {
    group: g,
    tick(t) {
      glints.forEach((glint, i) => {
        glint.material.opacity = 0.35 + 0.6 * Math.abs(Math.sin(t * 0.9 + i * 1.7));
      });
    },
  };
}

// A wall of books, and a warm lamp.
function library() {
  const g = new THREE.Group();
  const wall = new THREE.Mesh(new THREE.PlaneGeometry(8, 5), flat("#4b3527"));
  wall.position.set(0, 1.9, WALL_Z);
  g.add(wall);
  const spines = ["#a8433c", "#3f6aa8", "#4f8a58", "#c9a24d", "#7a4f8f", "#d8cbb5", "#2f4f5f", "#b86a3c"];
  for (let row = 0; row < 5; row++) {
    const y = 0.72 + row * 0.36;
    g.add(box(8, 0.03, 0.2, "#2f2018", 0, y, WALL_Z + 0.08));
    let x = -1.7;
    let n = row * 7;
    while (x < 1.7) {
      const w = 0.035 + ((n * 37) % 5) * 0.009;
      const h = 0.2 + ((n * 53) % 7) * 0.014;
      if ((n * 11) % 13 !== 0) {
        g.add(box(w, h, 0.14, spines[(n * 5 + row) % spines.length], x + w / 2, y + 0.015 + h / 2, WALL_Z + 0.1));
      }
      x += w + 0.006;
      n++;
    }
  }
  const lamp = glowSprite("rgba(255,205,130,0.55)", 1.3, 0.62, 1.95, WALL_Z + 0.3);
  g.add(lamp);
  return {
    group: g,
    tick(t) {
      lamp.material.opacity = (lamp.material.userData.full ?? 1) * (0.9 + Math.sin(t * 2.3) * 0.04);
    },
  };
}

const cozy = () => loadRoomAsset(room());
const indoor = () => loadRoomAsset(room(), undefined, {
  url: "/avatar/environments/kai-main-room-v2.glb", scene: "indoor",
  timeoutMs: 45000,
});
const BUILDERS = { room, cozy, indoor, night, sunset, sakura, seaside, library };

export const SCENES = ["plain", "room", "cozy", "indoor", "night", "sunset", "sakura", "seaside", "library", "auto"];

// `auto`: the scene for the hour where the page is open. Morning in her room,
// the afternoon outside, the sun going down in the evening, the night sky after.
export function sceneForHour(hour = roomHour()) {
  if (hour >= 5 && hour < 11) return "room";
  if (hour >= 11 && hour < 17) return "seaside";
  if (hour >= 17 && hour < 20) return "sunset";
  return "night";
}

// One scene at a time, swapped with a short fade so a change reads as the lights
// changing rather than a cut.
export class Backdrop {
  constructor(scene) {
    this.scene = scene;
    this.name = "plain";
    this.actual = "plain"; // what `auto` resolved to
    this.checked = 0;
    this.current = null;
    this.leaving = [];
    this.motionPreference = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)");
  }

  set(name) {
    if (!SCENES.includes(name)) return;
    const actual = name === "auto" ? sceneForHour() : name;
    if (name === this.name && actual === this.actual) return;
    this.name = name;
    this.actual = actual;
    const key = this.scene.getObjectByName("Kai key");
    const fill = this.scene.getObjectByName("Kai fill");
    if (key) key.color.set(actual === "indoor" ? 0xffecd6 : 0xffffff);
    if (fill) fill.color.set(actual === "indoor" ? 0xe3efff : 0xdfe8ff);
    if (this.current) this.leaving.push({ ...this.current, t: 0 });
    this.current = null;
    const build = BUILDERS[actual];
    if (!build) return;
    const built = build();
    built.group.traverse((o) => {
      // Drawn before anything else transparent (hair edges, the board), so
      // the fade never paints scenery over the avatar.
      o.renderOrder = -10;
      for (const m of [].concat(o.material || [])) {
        m.transparent = true;
        m.userData.full = m.opacity;
        m.opacity = 0;
      }
    });
    this.scene.add(built.group);
    this.current = { ...built, t: 0 };
  }

  tick(dt, time) {
    const reduced = this.motionPreference?.matches === true;
    const FADE = reduced ? 0.001 : 0.45;
    // `auto` follows the clock: looked at once a minute, changed when the hour
    // moves it on.
    if (this.name === "auto" && time - this.checked > 60) {
      this.checked = time;
      this.set("auto");
    }
    if (this.current) {
      this.current.t = Math.min(FADE, this.current.t + dt);
      const k = this.current.t / FADE;
      this.current.group.traverse((o) => {
        for (const m of [].concat(o.material || [])) m.opacity = (m.userData.full ?? 1) * k;
      });
      if (k >= 1) this.current.tick(reduced ? 0 : time);
    }
    this.leaving = this.leaving.filter((old) => {
      old.t += dt;
      const k = Math.max(0, 1 - old.t / FADE);
      old.group.traverse((o) => {
        for (const m of [].concat(o.material || [])) m.opacity = (m.userData.full ?? 1) * k;
      });
      if (k > 0) return true;
      this.scene.remove(old.group);
      dispose(old.group);
      return false;
    });
  }
}

export function dispose(group) {
  group.userData?.cancelRoomLoad?.();
  if (group.userData?.releaseRoom) { group.userData.releaseRoom(); return; }
  group.traverse((o) => {
    o.geometry?.dispose();
    for (const m of [].concat(o.material || [])) {
      m.map?.dispose();
      m.dispose();
    }
  });
}
