// scenes.js - what stands behind the avatar (Track B, kai/canvas SCENES).
//
// Built from a handful of primitives with unlit materials: the backdrop is
// scenery, so it should not change colour when the key light does, and flat
// colour sits well beside MToon's anime shading. Nothing here is loaded over the
// network, so a scene costs no download and cannot fail to arrive.
//
// The camera frames head and shoulders (kai-avatar.js: y 1.32, z 1.35, fov 28),
// so everything is placed for that crop: a wall ~3 m away fills the frame, and a
// window or the moon sits beside the head rather than behind it.

import * as THREE from "three";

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
function skyNow(hour = new Date().getHours()) {
  if (hour >= 7 && hour < 17) return { stops: ["#7fb8f5", "#d9ecff"], stars: 0 };
  if (hour >= 17 && hour < 20) return { stops: ["#5b4b8a", "#f08a5d", "#ffc58a"], stars: 0 };
  if (hour >= 5 && hour < 7) return { stops: ["#6a7fc0", "#f6b6a0"], stars: 0 };
  return { stops: ["#0b1026", "#24346b"], stars: 40 };
}

function room() {
  const g = new THREE.Group();
  // Wall, and a darker panelled band below a rail - the bottom of the crop.
  const wall = new THREE.Mesh(new THREE.PlaneGeometry(8, 5), flat("#e3d3bd"));
  wall.position.set(0, 1.9, WALL_Z);
  g.add(wall);
  const lower = new THREE.Mesh(new THREE.PlaneGeometry(8, 1.0), flat("#b89c7c"));
  lower.position.set(0, 0.5, WALL_Z + 0.005);
  g.add(lower);
  g.add(box(8, 0.035, 0.04, "#f4ede2", 0, 1.0, WALL_Z + 0.02));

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
  return { group: g, tick() {} };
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

const BUILDERS = { room, night };

export const SCENES = ["plain", "room", "night"];

// One scene at a time, swapped with a short fade so a change reads as the lights
// changing rather than a cut.
export class Backdrop {
  constructor(scene) {
    this.scene = scene;
    this.name = "plain";
    this.current = null;
    this.leaving = [];
  }

  set(name) {
    if (name === this.name || !SCENES.includes(name)) return;
    this.name = name;
    if (this.current) this.leaving.push({ ...this.current, t: 0 });
    this.current = null;
    const build = BUILDERS[name];
    if (!build) return;
    const built = build();
    built.group.traverse((o) => {
      // Drawn before anything else transparent (hair edges, the board), so
      // the fade never paints scenery over the avatar.
      o.renderOrder = -10;
      if (o.material) {
        o.material.transparent = true;
        o.material.userData.full = o.material.opacity;
        o.material.opacity = 0;
      }
    });
    this.scene.add(built.group);
    this.current = { ...built, t: 0 };
  }

  tick(dt, time) {
    const FADE = 0.45;
    if (this.current) {
      this.current.t = Math.min(FADE, this.current.t + dt);
      const k = this.current.t / FADE;
      this.current.group.traverse((o) => {
        if (o.material) o.material.opacity = (o.material.userData.full ?? 1) * k;
      });
      if (k >= 1) this.current.tick(time);
    }
    this.leaving = this.leaving.filter((old) => {
      old.t += dt;
      const k = Math.max(0, 1 - old.t / FADE);
      old.group.traverse((o) => {
        if (o.material) o.material.opacity = (o.material.userData.full ?? 1) * k;
      });
      if (k > 0) return true;
      this.scene.remove(old.group);
      dispose(old.group);
      return false;
    });
  }
}

export function dispose(group) {
  group.traverse((o) => {
    o.geometry?.dispose();
    if (o.material) {
      o.material.map?.dispose();
      o.material.dispose();
    }
  });
}
