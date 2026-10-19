// canvas.js - what Kai is showing beside the avatar (Track B, kai/canvas).
//
// The board is three places around the companion - left, right, top - holding a
// note, a timer or a 3D shape, plus a scene behind everything. The backend holds
// it; only its revision rides the device stream (`canvas` on every state frame),
// and a change here means one `GET /canvas`. Nothing on the chat or voice path
// waits for any of this, and the page works exactly as before without it: the
// module is imported lazily and `?canvas=off` skips it.
//
// Places are resolved against the camera every frame, as fractions of the view,
// so they stay beside the face on any screen: side by side on a wide stage,
// below the face on a narrow one. Panels are drawn over the avatar (no depth
// test) because a note half inside someone's hair is a note nobody can read.
//
// Tap a panel to take it down (DELETE /canvas/items/{slot}).

import * as THREE from "three";
import { Backdrop, SCENES, dispose } from "./scenes.js";

const DEPTH = 0.62; // metres from the camera: in front of the face (1.35)
const APPEAR_S = 0.28;
const FADE_S = 0.25;

// Where each place wants to be, [x, y] in normalised device coordinates, and
// how wide a panel may be: `width` as a share of the view's height, capped at
// `maxW` of its width. The centre is then pulled in until the whole panel is on
// screen (see place()), so a panel is never cut off by the edge of the stage and
// the middle of the view - her face - stays clear. Wide is the desktop stage
// while the board is open; narrow is a phone.
const EDGE = 0.035; // NDC margin from the frame
const PLACES = {
  wide: { left: [-1, 0], right: [1, 0], top: [0, 1], width: 0.5, maxW: 0.33 },
  narrow: { left: [-1, -1], right: [1, -1], top: [0, 1], width: 0.36, maxW: 0.47 },
};

const STYLES = `
.kai-hud .scenes{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
.kai-hud .scenes button{flex:1;padding:5px 4px;cursor:pointer;font:inherit;font-size:11px;color:inherit;
  background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:8px}
.kai-hud .scenes button:hover{background:rgba(255,255,255,.1)}
.kai-hud .scenes button[aria-pressed=true]{background:#7c5cff;border-color:#9c84ff;color:#fff}
`;

const FONT = "'IBM Plex Sans', 'Hiragino Sans', 'Noto Sans CJK JP', system-ui, sans-serif";

// -- drawing ------------------------------------------------------------------

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

// Wrap by characters as well as words: Japanese has no spaces to break on.
function wrap(ctx, text, width) {
  const out = [];
  let line = "";
  for (const token of text.match(/\S+\s*|\s+/g) || []) {
    const pieces = ctx.measureText(token).width > width ? [...token] : [token];
    for (const piece of pieces) {
      if (ctx.measureText(line + piece).width > width && line) {
        out.push(line.trimEnd());
        line = piece.trimStart();
      } else {
        line += piece;
      }
    }
  }
  if (line.trim()) out.push(line.trimEnd());
  return out;
}

const W = 640;
const PAD = 38;

function frame(ctx, h, accent) {
  ctx.clearRect(0, 0, W, h);
  roundRect(ctx, 4, 4, W - 8, h - 8, 34);
  ctx.fillStyle = "rgba(16,19,28,0.86)";
  ctx.fill();
  ctx.lineWidth = 3;
  ctx.strokeStyle = "rgba(255,255,255,0.16)";
  ctx.stroke();
  ctx.fillStyle = accent;
  roundRect(ctx, 4, 4, 12, h - 8, 6);
  ctx.fill();
  // The dismiss mark, so a tap has somewhere obvious to land.
  ctx.fillStyle = "rgba(255,255,255,0.35)";
  ctx.font = `400 34px ${FONT}`;
  ctx.textAlign = "right";
  ctx.fillText("×", W - 26, 50);
  ctx.textAlign = "left";
}

function noteCanvas(item) {
  const c = document.createElement("canvas");
  c.width = W;
  const ctx = c.getContext("2d");
  ctx.font = `600 42px ${FONT}`;
  const title = item.title ? wrap(ctx, item.title, W - PAD * 2 - 30).slice(0, 2) : [];
  ctx.font = `400 33px ${FONT}`;
  const bullet = item.lines.length > 1;
  const body = [];
  for (const line of item.lines) {
    wrap(ctx, line, W - PAD * 2 - (bullet ? 30 : 0)).forEach((part, i) =>
      body.push({ text: part, first: i === 0 }),
    );
  }
  const shown = body.slice(0, 11);
  c.height = Math.max(180, PAD * 2 + title.length * 52 + (title.length && shown.length ? 14 : 0) + shown.length * 44);
  frame(ctx, c.height, "#8f7bff");
  let y = PAD + 36;
  ctx.fillStyle = "#ffffff";
  ctx.font = `600 42px ${FONT}`;
  for (const line of title) {
    ctx.fillText(line, PAD, y);
    y += 52;
  }
  if (title.length && shown.length) y += 14;
  ctx.font = `400 33px ${FONT}`;
  ctx.fillStyle = "rgba(235,238,245,0.92)";
  for (const { text, first } of shown) {
    if (bullet && first) ctx.fillText("•", PAD, y);
    ctx.fillText(text, PAD + (bullet ? 30 : 0), y);
    y += 44;
  }
  return c;
}

function clock(seconds) {
  const s = Math.max(0, Math.ceil(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${pad(m)}:${pad(s % 60)}`;
}

function drawTimer(ctx, item, remaining) {
  const h = ctx.canvas.height;
  const done = remaining <= 0;
  frame(ctx, h, done ? "#f2cf5b" : "#5fbf7f");
  ctx.fillStyle = "rgba(235,238,245,0.85)";
  ctx.font = `500 32px ${FONT}`;
  ctx.fillText(wrap(ctx, item.title || "Timer", W - PAD * 2 - 30)[0] || "", PAD, PAD + 30);
  ctx.fillStyle = done ? "#f2cf5b" : "#ffffff";
  ctx.font = `600 104px ui-monospace, 'IBM Plex Mono', monospace`;
  ctx.fillText(done ? "Done" : clock(remaining), PAD, PAD + 150);
  const total = item.total_s || 1;
  const k = Math.max(0, Math.min(1, remaining / total));
  roundRect(ctx, PAD, h - PAD - 14, W - PAD * 2, 14, 7);
  ctx.fillStyle = "rgba(255,255,255,0.12)";
  ctx.fill();
  if (k > 0) {
    roundRect(ctx, PAD, h - PAD - 14, (W - PAD * 2) * k, 14, 7);
    ctx.fillStyle = "#5fbf7f";
    ctx.fill();
  }
}

function labelCanvas(text) {
  const c = document.createElement("canvas");
  c.width = W;
  c.height = 110;
  const ctx = c.getContext("2d");
  roundRect(ctx, 4, 4, W - 8, 102, 50);
  ctx.fillStyle = "rgba(16,19,28,0.8)";
  ctx.fill();
  ctx.fillStyle = "#fff";
  ctx.font = `600 44px ${FONT}`;
  ctx.textAlign = "center";
  ctx.fillText(wrap(ctx, text, W - 80)[0] || "", W / 2, 72);
  return c;
}

function panel(canvasEl) {
  const texture = new THREE.CanvasTexture(canvasEl);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  const mesh = new THREE.Mesh(
    new THREE.PlaneGeometry(1, canvasEl.height / canvasEl.width),
    new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthTest: false, depthWrite: false }),
  );
  mesh.renderOrder = 20;
  return mesh;
}

const SHAPES = {
  cube: () => new THREE.BoxGeometry(0.62, 0.62, 0.62),
  sphere: () => new THREE.SphereGeometry(0.42, 40, 24),
  cone: () => new THREE.ConeGeometry(0.4, 0.8, 40),
  cylinder: () => new THREE.CylinderGeometry(0.34, 0.34, 0.7, 40),
  torus: () => new THREE.TorusGeometry(0.32, 0.13, 24, 64),
  pyramid: () => new THREE.ConeGeometry(0.48, 0.72, 4),
};

// One item as a group sized to width 1; the frame loop scales and places it.
function build(item) {
  const group = new THREE.Group();
  // `ratio` is height over width, the group being one unit wide.
  group.userData = { item, born: null, leaving: null, spin: null, timer: null, ratio: 1 };
  if (item.kind === "shape") {
    const mesh = new THREE.Mesh(
      (SHAPES[item.shape] || SHAPES.cube)(),
      new THREE.MeshStandardMaterial({ color: item.color || "#5b8def", roughness: 0.42, metalness: 0.08 }),
    );
    mesh.rotation.set(0.45, 0.6, 0);
    mesh.renderOrder = 19;
    group.add(mesh);
    group.userData.spin = mesh;
    const label = panel(labelCanvas(item.title || item.shape));
    label.position.y = -0.55;
    group.add(label);
  } else if (item.kind === "timer") {
    const c = document.createElement("canvas");
    c.width = W;
    c.height = 300;
    const mesh = panel(c);
    group.add(mesh);
    group.userData.ratio = c.height / c.width;
    group.userData.timer = {
      ctx: c.getContext("2d"),
      texture: mesh.material.map,
      endsAt: performance.now() / 1000 + (item.remaining_s ?? 0),
      shown: null,
      rang: (item.remaining_s ?? 0) <= 0,
    };
  } else {
    const c = noteCanvas(item);
    group.add(panel(c));
    group.userData.ratio = c.height / c.width;
  }
  return group;
}

// Three short beeps. A timer that only changes colour is a timer you miss from
// across the room.
function chime() {
  try {
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    for (let i = 0; i < 3; i++) {
      const osc = ac.createOscillator();
      const gain = ac.createGain();
      osc.frequency.value = 880;
      gain.gain.setValueAtTime(0.0001, ac.currentTime + i * 0.28);
      gain.gain.exponentialRampToValueAtTime(0.18, ac.currentTime + i * 0.28 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + i * 0.28 + 0.2);
      osc.connect(gain).connect(ac.destination);
      osc.start(ac.currentTime + i * 0.28);
      osc.stop(ac.currentTime + i * 0.28 + 0.22);
    }
    setTimeout(() => ac.close(), 1500);
  } catch {}
}

// -- the board ------------------------------------------------------------------

export function createCanvas({ avatar, fetchImpl = (...a) => fetch(...a) }) {
  const { scene, camera, renderer } = avatar;
  const root = new THREE.Group();
  scene.add(root);
  const backdrop = new Backdrop(scene);
  const shown = new Map(); // slot -> group
  let revision = null;
  let sceneName = "plain";
  let buttons = null;
  let pending = null;

  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector3();
  const tmp = new THREE.Vector3();

  function layout() {
    const aspect = camera.aspect || 1;
    return aspect >= 0.95 ? PLACES.wide : PLACES.narrow;
  }

  async function refresh() {
    if (pending) return pending;
    pending = (async () => {
      try {
        const res = await fetchImpl("/canvas", { credentials: "same-origin" });
        if (!res.ok) return;
        apply(await res.json());
      } catch (e) {
        console.warn("[canvas] cannot read the board", e);
      } finally {
        pending = null;
      }
    })();
    return pending;
  }

  function apply(board) {
    revision = board.revision;
    sceneName = board.scene || "plain";
    backdrop.set(sceneName);
    renderButtons();
    const now = performance.now() / 1000;
    const wanted = new Map((board.items || []).map((item) => [item.slot, item]));
    for (const [slot, group] of shown) {
      const next = wanted.get(slot);
      if (!next || next.id !== group.userData.item.id) leave(slot);
    }
    for (const [slot, item] of wanted) {
      if (shown.has(slot)) continue;
      const group = build(item);
      group.userData.born = now;
      group.userData.expiresAt = now + (item.expires_in_s ?? 900);
      root.add(group);
      shown.set(slot, group);
      // A glance at what just appeared: the thing that makes it Kai showing
      // you something rather than a notification arriving.
      const { x, y } = anchor(group.userData);
      avatar.lookToward?.(x, -y);
    }
    window.dispatchEvent(new CustomEvent("kai-board", { detail: { count: shown.size, scene: sceneName } }));
    window.dispatchEvent(new CustomEvent("kai-scene", { detail: { scene: sceneName } }));
  }

  function leave(slot) {
    const group = shown.get(slot);
    if (!group) return;
    shown.delete(slot);
    group.userData.leaving = performance.now() / 1000;
  }

  // The panel's size and centre for this frame: as wide as allowed, then moved
  // in from the edge it wants until all of it fits.
  function anchor(data) {
    const places = layout();
    const viewH = 2 * DEPTH * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    const viewW = viewH * (camera.aspect || 1);
    let size = Math.min(viewH * places.width, viewW * places.maxW);
    if (data.item.kind === "shape") size *= 0.62;
    const halfW = size / viewW; // half the panel's width, in NDC
    const halfH = (size * data.ratio) / viewH;
    const [wantX, wantY] = places[data.item.slot] || places.top;
    const fit = (want, half) =>
      Math.sign(want) * Math.min(Math.abs(want), Math.max(0, 1 - EDGE - half));
    return { size, x: fit(wantX, halfW), y: fit(wantY, halfH) };
  }

  function place(group, now, dt) {
    const data = group.userData;
    const { size, x, y } = anchor(data);
    ndc.set(x, y, 0.5).unproject(camera);
    tmp.copy(ndc).sub(camera.position).normalize();
    group.position.copy(camera.position).addScaledVector(tmp, DEPTH);
    group.quaternion.copy(camera.quaternion);
    const k = Math.min(1, (now - data.born) / APPEAR_S);
    const grow = 1 - Math.pow(1 - k, 3);
    let fade = 1;
    if (data.leaving !== null) fade = Math.max(0, 1 - (now - data.leaving) / FADE_S);
    group.scale.setScalar(size * (0.85 + 0.15 * grow));
    group.traverse((o) => {
      if (o.material) {
        o.material.transparent = true;
        o.material.opacity = grow * fade;
      }
    });
    if (data.spin) data.spin.rotation.y += dt * 0.6;
    if (data.timer) tickTimer(data);
    return fade > 0;
  }

  function tickTimer(data) {
    const t = data.timer;
    const remaining = t.endsAt - performance.now() / 1000;
    const text = remaining <= 0 ? "done" : clock(remaining);
    if (text === t.shown) return;
    t.shown = text;
    drawTimer(t.ctx, data.item, remaining);
    t.texture.needsUpdate = true;
    if (remaining <= 0 && !t.rang) {
      t.rang = true;
      chime();
      window.dispatchEvent(new CustomEvent("kai-timer-done", { detail: { title: data.item.title } }));
    }
  }

  const leaving = new Set();
  function frame(dt, time) {
    backdrop.tick(dt, time);
    const now = performance.now() / 1000;
    for (const [slot, group] of shown) {
      if (now >= group.userData.expiresAt) leave(slot);
    }
    for (const group of root.children) {
      if (!place(group, now, dt)) leaving.add(group);
    }
    for (const group of leaving) {
      root.remove(group);
      dispose(group);
    }
    if (leaving.size) {
      leaving.clear();
      window.dispatchEvent(new CustomEvent("kai-board", { detail: { count: shown.size, scene: sceneName } }));
    }
  }
  avatar.frameHooks?.add(frame);

  // Tap to take something down.
  renderer.domElement.addEventListener("pointerup", (event) => {
    if (!shown.size) return;
    const rect = renderer.domElement.getBoundingClientRect();
    const pointer = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects([...shown.values()], true)[0];
    if (!hit) return;
    let group = hit.object;
    while (group.parent && group.parent !== root) group = group.parent;
    const slot = group.userData.item?.slot;
    if (!slot) return;
    leave(slot);
    fetchImpl(`/canvas/items/${slot}`, { method: "DELETE", credentials: "same-origin" }).catch(() => {});
  });

  // The device stream's `canvas` revision, from kai-avatar.js's feed.
  window.addEventListener("kai-canvas", (e) => {
    if (e.detail !== revision) refresh();
  });

  async function setScene(name) {
    if (!SCENES.includes(name)) return false;
    const previous = sceneName;
    backdrop.set(name);
    sceneName = name;
    renderButtons();
    window.dispatchEvent(new CustomEvent("kai-scene", { detail: { scene: name, pending: true } }));
    const res = await fetchImpl("/canvas/scene", {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scene: name }),
    }).catch(() => null);
    if (!res?.ok) {
      backdrop.set(previous);
      sceneName = previous;
      renderButtons();
      window.dispatchEvent(new CustomEvent("kai-scene", { detail: { scene: previous, failed: true } }));
      refresh(); // another client may have changed the board while the PUT failed
      return false;
    }
    window.dispatchEvent(new CustomEvent("kai-scene", { detail: { scene: name } }));
    return true;
  }

  function renderButtons() {
    if (!buttons) return;
    for (const b of buttons.children) b.setAttribute("aria-pressed", String(b.dataset.scene === sceneName));
  }

  refresh();

  return {
    refresh,
    setScene,
    scenes: [...SCENES],
    get scene() {
      return sceneName;
    },
    get items() {
      return [...shown.values()].map((g) => g.userData.item);
    },
    // A "Scene" row in the wardrobe HUD, under the persona cards.
    mount(hud) {
      const body = hud?.querySelector(".body");
      if (!body) return;
      if (!document.getElementById("kai-canvas-css")) {
        const style = document.createElement("style");
        style.id = "kai-canvas-css";
        style.textContent = STYLES;
        document.head.append(style);
      }
      buttons = document.createElement("div");
      buttons.className = "scenes";
      buttons.setAttribute("role", "group");
      for (const name of SCENES) {
        const b = document.createElement("button");
        b.type = "button";
        b.dataset.scene = name;
        b.textContent = name[0].toUpperCase() + name.slice(1);
        b.addEventListener("click", () => setScene(name));
        buttons.append(b);
      }
      const label = document.createElement("label");
      label.className = "t";
      label.textContent = "Scene";
      const row = document.createElement("div");
      row.append(label, buttons);
      const personas = body.querySelector(".personas")?.parentElement;
      if (personas) personas.after(row);
      else body.prepend(row);
      renderButtons();
    },
  };
}
