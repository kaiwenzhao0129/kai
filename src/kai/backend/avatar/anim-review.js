// anim-review.js - Local Animation Review Mode for authored Blender / Mixamo / VRM clips.
// Activated only when the page URL contains ?review=1 or ?anim-review=1.
// Provides action selection, pause, scrub, playback speed, telemetry,
// and toggleable visual contact / room anchor debug overlays.

import * as THREE from "three";

const REVIEW_STYLES = `
#kai-anim-review {
  position: fixed;
  bottom: 16px;
  right: 16px;
  width: 340px;
  max-height: 85vh;
  overflow-y: auto;
  background: rgba(13, 17, 23, 0.94);
  backdrop-filter: blur(12px);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 12px;
  box-shadow: 0 16px 36px rgba(0, 0, 0, 0.55);
  color: #e2e8f0;
  font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
  font-size: 11px;
  line-height: 1.4;
  z-index: 99999;
  padding: 12px;
  user-select: none;
}
#kai-anim-review header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid rgba(255, 255, 255, 0.1);
  padding-bottom: 8px;
  margin-bottom: 10px;
}
#kai-anim-review h2 {
  margin: 0;
  font-size: 13px;
  font-weight: 700;
  color: #38bdf8;
  display: flex;
  align-items: center;
  gap: 6px;
}
#kai-anim-review .badge {
  font-size: 9px;
  background: rgba(56, 189, 248, 0.2);
  color: #38bdf8;
  padding: 2px 5px;
  border-radius: 4px;
}
#kai-anim-review section {
  margin-bottom: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  padding-bottom: 8px;
}
#kai-anim-review section:last-child {
  border-bottom: none;
  margin-bottom: 0;
  padding-bottom: 0;
}
#kai-anim-review .title {
  font-size: 10px;
  font-weight: 600;
  color: #94a3b8;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 6px;
}
#kai-anim-review .btn-group {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-bottom: 6px;
}
#kai-anim-review button {
  background: rgba(255, 255, 255, 0.07);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #e2e8f0;
  border-radius: 6px;
  padding: 4px 7px;
  font-size: 10px;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.15s ease;
}
#kai-anim-review button:hover {
  background: rgba(56, 189, 248, 0.25);
  border-color: #38bdf8;
  color: #fff;
}
#kai-anim-review button.active {
  background: #0284c7;
  border-color: #38bdf8;
  color: #fff;
  font-weight: 600;
}
#kai-anim-review .slider-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
#kai-anim-review input[type="range"] {
  flex: 1;
  accent-color: #38bdf8;
  height: 4px;
  background: rgba(255, 255, 255, 0.15);
  border-radius: 2px;
}
#kai-anim-review .telemetry-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 8px;
  font-size: 10px;
  background: rgba(0, 0, 0, 0.25);
  padding: 6px 8px;
  border-radius: 6px;
}
#kai-anim-review .weight-bar-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  margin-bottom: 3px;
}
#kai-anim-review .weight-bar-label {
  width: 68px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
#kai-anim-review .weight-bar-outer {
  flex: 1;
  height: 6px;
  background: rgba(255, 255, 255, 0.08);
  border-radius: 3px;
  overflow: hidden;
  position: relative;
}
#kai-anim-review .weight-bar-inner {
  height: 100%;
  background: #38bdf8;
  width: 0%;
  transition: width 0.08s ease;
}
#kai-anim-review .weight-bar-arm {
  height: 100%;
  background: #f472b6;
  width: 0%;
  transition: width 0.08s ease;
}
#kai-anim-review .overlay-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  margin-bottom: 4px;
  cursor: pointer;
}
#kai-anim-review .contact-status {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 4px;
}
#kai-anim-review .contact-on { background: #22c55e; box-shadow: 0 0 6px #22c55e; }
#kai-anim-review .contact-off { background: #ef4444; }
`;

export function initAnimationReview(avatar) {
  if (document.getElementById("kai-anim-review")) return;

  const style = document.createElement("style");
  style.id = "kai-anim-review-css";
  style.textContent = REVIEW_STYLES;
  document.head.append(style);

  const container = document.createElement("div");
  container.id = "kai-anim-review";
  container.setAttribute("role", "dialog");
  container.setAttribute("aria-label", "Animation Review Mode");

  container.innerHTML = `
    <header>
      <h2><span>🎬</span> Anim Review <span class="badge" id="ar-fps">-- fps</span></h2>
      <button id="ar-minimize" type="button" title="Minimize">−</button>
    </header>

    <div id="ar-body">
      <section>
        <div class="title">Locomotion & Chair Actions</div>
        <div class="btn-group">
          <button data-act="idle">Idle</button>
          <button data-act="start_walk">Start Walk</button>
          <button data-act="walk">Walk</button>
          <button data-act="stop_walk">Stop Walk</button>
        </div>
        <div class="btn-group">
          <button data-act="sit_down">Sit Down</button>
          <button data-act="sit">Seated</button>
          <button data-act="stand_up">Stand Up</button>
          <button data-act="replay" style="color:#fbbf24">↺ Replay</button>
        </div>
      </section>

      <section>
        <div class="title">Playback & Scrub Controls</div>
        <div class="slider-row">
          <button id="ar-pause-btn" style="min-width:54px">⏸ Pause</button>
          <span style="font-size:10px">Speed:</span>
          <input type="range" id="ar-speed" min="0.1" max="2.0" step="0.1" value="1.0">
          <span id="ar-speed-val" style="min-width:30px">1.0x</span>
        </div>
        <div class="slider-row">
          <span style="font-size:10px">Scrub:</span>
          <input type="range" id="ar-scrub" min="0" max="3.0" step="0.02" value="0">
          <span id="ar-scrub-val" style="min-width:36px">0.00s</span>
        </div>
      </section>

      <section>
        <div class="title">Telemetry</div>
        <div class="telemetry-grid">
          <div>Root X/Z: <span id="ar-root-xz" style="color:#38bdf8">0.00, 0.00</span></div>
          <div>Root Y: <span id="ar-root-y" style="color:#38bdf8">0.000</span></div>
          <div>Pelvis ΔY: <span id="ar-pelvis-y" style="color:#a78bfa">0.000</span></div>
          <div>Transition: <span id="ar-trans" style="color:#f59e0b">none</span></div>
          <div>L Foot: <span id="ar-lf-dot" class="contact-status contact-off"></span><span id="ar-lf-h">0cm</span></div>
          <div>R Foot: <span id="ar-rf-dot" class="contact-status contact-off"></span><span id="ar-rf-h">0cm</span></div>
        </div>
      </section>

      <section>
        <div class="title">Active Clip Weights (Torso / Arms)</div>
        <div id="ar-weights-list"></div>
      </section>

      <section>
        <div class="title">Debug Visual Overlays</div>
        <label class="overlay-toggle">
          <input type="checkbox" id="ar-ov-contact" checked>
          <span>Foot Contact Spheres (Green=Grounded, Red=Air)</span>
        </label>
        <label class="overlay-toggle">
          <input type="checkbox" id="ar-ov-anchors" checked>
          <span>Room Anchors (Chair, Desk, Mug)</span>
        </label>
      </section>
    </div>
  `;

  document.body.appendChild(container);

  // --- Visual Overlays (Three.js) ---
  const overlayGroup = new THREE.Group();
  overlayGroup.name = "KaiAnimationReviewOverlays";
  avatar.scene.add(overlayGroup);

  // 1. Foot Contact Spheres
  const footSphereGeo = new THREE.SphereGeometry(0.038, 16, 16);
  const leftFootMat = new THREE.MeshBasicMaterial({ color: 0xef4444, wireframe: true });
  const rightFootMat = new THREE.MeshBasicMaterial({ color: 0xef4444, wireframe: true });
  const leftFootMesh = new THREE.Mesh(footSphereGeo, leftFootMat);
  const rightFootMesh = new THREE.Mesh(footSphereGeo, rightFootMat);
  overlayGroup.add(leftFootMesh);
  overlayGroup.add(rightFootMesh);

  // 2. Room Anchors Visualizer
  const anchorsGroup = new THREE.Group();
  overlayGroup.add(anchorsGroup);
  let anchorsBuilt = false;

  function buildAnchorHelpers() {
    if (anchorsBuilt) return;
    const anchorNames = ["Chair_Seat", "Desk_Surface", "Mug_Contact"];
    for (const name of anchorNames) {
      const obj = avatar.scene.getObjectByName(name);
      if (obj) {
        const helper = new THREE.AxesHelper(0.18);
        obj.add(helper);
        anchorsBuilt = true;
      }
    }
  }

  // --- DOM Elements & State ---
  const bodyEl = document.getElementById("ar-body");
  const minimizeBtn = document.getElementById("ar-minimize");
  const fpsEl = document.getElementById("ar-fps");
  const pauseBtn = document.getElementById("ar-pause-btn");
  const speedSlider = document.getElementById("ar-speed");
  const speedVal = document.getElementById("ar-speed-val");
  const scrubSlider = document.getElementById("ar-scrub");
  const scrubVal = document.getElementById("ar-scrub-val");
  const rootXzEl = document.getElementById("ar-root-xz");
  const rootYEl = document.getElementById("ar-root-y");
  const pelvisYEl = document.getElementById("ar-pelvis-y");
  const transEl = document.getElementById("ar-trans");
  const lfDot = document.getElementById("ar-lf-dot");
  const rfDot = document.getElementById("ar-rf-dot");
  const lfHeightEl = document.getElementById("ar-lf-h");
  const rfHeightEl = document.getElementById("ar-rf-h");
  const weightsListEl = document.getElementById("ar-weights-list");
  const contactToggle = document.getElementById("ar-ov-contact");
  const anchorsToggle = document.getElementById("ar-ov-anchors");

  let isMinimized = false;
  minimizeBtn.onclick = () => {
    isMinimized = !isMinimized;
    bodyEl.style.display = isMinimized ? "none" : "block";
    minimizeBtn.textContent = isMinimized ? "+" : "−";
  };

  let lastSelectedAction = "idle";
  container.querySelectorAll("button[data-act]").forEach((btn) => {
    btn.onclick = () => {
      const act = btn.dataset.act;
      if (act === "replay") {
        avatar.body?.review?.playAction(lastSelectedAction);
      } else {
        lastSelectedAction = act;
        avatar.body?.review?.playAction(act);
      }
    };
  });

  pauseBtn.onclick = () => {
    const review = avatar.body?.review;
    if (!review) return;
    const paused = !review.isPaused();
    review.setPaused(paused);
    pauseBtn.textContent = paused ? "▶ Play" : "⏸ Pause";
    pauseBtn.classList.toggle("active", paused);
  };

  speedSlider.oninput = () => {
    const val = parseFloat(speedSlider.value);
    speedVal.textContent = val.toFixed(1) + "x";
    avatar.body?.review?.setSpeed(val);
  };

  scrubSlider.oninput = () => {
    const val = parseFloat(scrubSlider.value);
    scrubVal.textContent = val.toFixed(2) + "s";
    avatar.body?.review?.scrub(lastSelectedAction, val);
  };

  // FPS Tracking
  let frameCount = 0;
  let lastTime = performance.now();
  let currentFps = 60;

  // Frame Hook for Overlay Updates and Telemetry
  const frameHook = (dt, time) => {
    frameCount++;
    const now = performance.now();
    if (now - lastTime >= 500) {
      currentFps = Math.round((frameCount * 1000) / (now - lastTime));
      fpsEl.textContent = `${currentFps} fps`;
      frameCount = 0;
      lastTime = now;
    }

    const review = avatar.body?.review;
    if (!review) return;
    const state = review.state;

    // 1. Update Telemetry Displays
    rootXzEl.textContent = `${state.x.toFixed(2)}, ${state.z.toFixed(2)}`;
    rootYEl.textContent = state.y.toFixed(3);
    pelvisYEl.textContent = state.pelvisDelta.toFixed(3);
    transEl.textContent = state.activeTransition || (state.walk > 0.05 ? "walking" : state.sit > 0.05 ? "seated" : "idle");

    const lfGrounded = state.footContacts.left;
    const rfGrounded = state.footContacts.right;
    lfDot.className = "contact-status " + (lfGrounded ? "contact-on" : "contact-off");
    rfDot.className = "contact-status " + (rfGrounded ? "contact-on" : "contact-off");
    lfHeightEl.textContent = `${(state.leftFootHeight * 100).toFixed(1)}cm`;
    rfHeightEl.textContent = `${(state.rightFootHeight * 100).toFixed(1)}cm`;

    // 2. Update Foot Contact Visual Spheres
    const showContact = contactToggle.checked;
    leftFootMesh.visible = showContact;
    rightFootMesh.visible = showContact;

    if (showContact) {
      const lf = avatar._bone("leftFoot");
      const rf = avatar._bone("rightFoot");
      if (lf) {
        lf.getWorldPosition(leftFootMesh.position);
        leftFootMat.color.setHex(lfGrounded ? 0x22c55e : 0xef4444);
      }
      if (rf) {
        rf.getWorldPosition(rightFootMesh.position);
        rightFootMat.color.setHex(rfGrounded ? 0x22c55e : 0xef4444);
      }
    }

    // 3. Anchors Helper
    buildAnchorHelpers();
    anchorsGroup.visible = anchorsToggle.checked;

    // 4. Update Weights Inspector Bars
    const weights = state.weights;
    const armWeights = state.armWeights;
    const keys = Object.keys(weights);
    if (keys.length > 0) {
      let html = "";
      for (const k of keys) {
        const w = (weights[k] || 0) * 100;
        const aw = (armWeights[k] || 0) * 100;
        html += `
          <div class="weight-bar-wrap">
            <span class="weight-bar-label">${k}</span>
            <div class="weight-bar-outer" title="Torso: ${w.toFixed(0)}%, Arm: ${aw.toFixed(0)}%">
              <div class="weight-bar-inner" style="width:${w}%"></div>
              <div class="weight-bar-arm" style="width:${aw}%"></div>
            </div>
            <span style="font-size:9px;width:32px;text-align:right">${(weights[k] || 0).toFixed(2)}</span>
          </div>
        `;
      }
      weightsListEl.innerHTML = html;
    }
  };

  avatar.frameHooks.add(frameHook);
  console.info("[anim-review] Animation review mode active (controls isolated from companion UI)");

  return {
    destroy() {
      avatar.frameHooks.delete(frameHook);
      overlayGroup.removeFromParent();
      container.remove();
      style.remove();
    },
  };
}
