// Optional local glTF environment, using the same Three loader as the wardrobe.
// A missing asset keeps the procedural room; late loads cannot revive old scenes.
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

import { deepDispose as releaseRoom } from "../wardrobe/dispose.js";

export function loadRoomAsset(fallback, loader = new GLTFLoader()) {
  const group = fallback.group;
  const report = (state) => {
    if (globalThis.window?.dispatchEvent && globalThis.CustomEvent)
      window.dispatchEvent(new CustomEvent("kai-room-asset", { detail: { state } }));
  };
  let cancelled = false;
  group.userData.cancelRoomLoad = () => { cancelled = true; };
  group.userData.releaseRoom = () => releaseRoom(group);
  group.userData.roomAssetState = "loading";
  loader.load("/avatar/environments/cozy-room-v1.glb", (gltf) => {
    if (cancelled) { releaseRoom(gltf.scene); return; }
    // Match the in-progress backdrop fade when the asynchronous asset arrives.
    let opacity = 1;
    group.traverse((o) => {
      if (o.material) opacity = o.material.opacity / (o.material.userData.full || 1);
    });
    for (const child of [...group.children]) { group.remove(child); releaseRoom(child); }
    gltf.scene.traverse((o) => {
      o.renderOrder = -10;
      if (o.isLight) o.visible = false; // reuse Kai's existing lighting budget
      for (const m of [].concat(o.material || [])) {
        m.userData.full ??= m.opacity;
        m.transparent = true;
        m.opacity = m.userData.full * opacity;
      }
    });
    group.add(gltf.scene);
    group.userData.roomAssetState = "ready";
    report("ready");
  }, undefined, () => {
    if (cancelled) return;
    group.userData.roomAssetState = "fallback";
    report("fallback");
    console.warn("[kai-room] Cozy asset unavailable; using procedural Room.");
  });
  return { group, tick(t) {
    if (group.userData.roomAssetState !== "ready") fallback.tick(t);
  } };
}
