// Optional local glTF environment, using the same Three loader as the wardrobe.
// A missing asset keeps the procedural room; late loads cannot revive old scenes.
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

import { deepDispose as releaseRoom } from "../wardrobe/dispose.js";

export function loadRoomAsset(fallback, loader = new GLTFLoader(), {
  url = "/avatar/environments/cozy-room-v1.glb", scene = "cozy", timeoutMs = 20000,
} = {}) {
  const group = fallback.group;
  const report = (state) => {
    if (globalThis.window?.dispatchEvent && globalThis.CustomEvent)
      window.dispatchEvent(new CustomEvent("kai-room-asset", { detail: { state, scene } }));
  };
  let cancelled = false;
  let timer;
  group.userData.cancelRoomLoad = () => { cancelled = true; clearTimeout(timer); };
  group.userData.releaseRoom = () => releaseRoom(group);
  group.userData.roomAssetState = "loading";
  const fail = () => {
    if (cancelled || group.userData.roomAssetState !== "loading") return;
    clearTimeout(timer);
    group.userData.roomAssetState = "fallback";
    report("fallback");
    console.warn("[kai-room] Room asset unavailable; using procedural Room.");
  };
  timer = setTimeout(fail, timeoutMs);
  report("loading");
  loader.load(url, (gltf) => {
    clearTimeout(timer);
    if (group.userData.roomAssetState !== "loading") { releaseRoom(gltf.scene); return; }
    if (cancelled) { releaseRoom(gltf.scene); return; }
    // Match the in-progress backdrop fade when the asynchronous asset arrives.
    let opacity = 1;
    group.traverse((o) => {
      for (const m of [].concat(o.material || []))
        opacity = m.opacity / (m.userData.full || 1);
    });
    for (const child of [...group.children]) { group.remove(child); releaseRoom(child); }
    gltf.scene.traverse((o) => {
      o.renderOrder = -10;
      if (o.isLight) o.visible = false; // reuse Kai's existing lighting budget
      for (const m of [].concat(o.material || [])) {
        // Blender exports the linear irradiance atlas through emissiveTexture.
        // Keep the source base color/normal/roughness PBR maps and use UV1 for
        // baked room lighting; Kai itself still uses the shared dynamic rig.
        if (m.emissiveMap && (m.userData.kaiLightmap ||
            (scene === "indoor" && m.emissiveMap.channel === 1))) {
          m.lightMap = m.emissiveMap;
          m.lightMap.colorSpace = "";
          m.lightMapIntensity = 0.7;
          m.emissiveMap = null;
          m.emissive.set(0x000000);
          m.needsUpdate = true;
        }
        m.userData.full ??= m.opacity;
        m.transparent = true;
        m.opacity = m.userData.full * opacity;
      }
    });
    group.add(gltf.scene);
    group.userData.roomAssetState = "ready";
    report("ready");
  }, undefined, fail);
  return { group, tick(t) {
    if (group.userData.roomAssetState !== "ready") fallback.tick(t);
  } };
}
