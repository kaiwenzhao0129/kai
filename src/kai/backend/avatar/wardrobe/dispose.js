// Module 35 · Companion — GPU resource teardown.
//
// three.js never frees GPU memory on its own: removing an object from the scene
// leaves its VBOs, textures and compiled programs resident until .dispose() is
// called. On an iGPU (shared system RAM) repeated swaps without this = leak →
// eventual WebGL context loss.

/**
 * Collect every texture reachable from a material. Covers:
 *  - standard props (map, normalMap, emissiveMap, ...)
 *  - MToon / ShaderMaterial uniforms (shadeMultiplyTexture, matcapTexture, rimMultiplyTexture, ...)
 */
function collectTextures(material, out) {
  for (const value of Object.values(material)) {
    if (value && value.isTexture) out.add(value);
  }
  if (material.uniforms) {
    for (const uniform of Object.values(material.uniforms)) {
      const v = uniform && uniform.value;
      if (!v) continue;
      if (v.isTexture) out.add(v);
      else if (Array.isArray(v)) v.forEach((t) => t && t.isTexture && out.add(t));
    }
  }
}

function disposeTexture(texture) {
  // GLTFLoader decodes images to ImageBitmap in Chromium; those hold decoded
  // pixels in CPU/shared memory until explicitly closed.
  const data = texture.source?.data ?? texture.image;
  texture.dispose();
  if (data && typeof data.close === 'function') {
    try { data.close(); } catch { /* already closed */ }
  }
}

/**
 * Dispose everything under `root` and detach it from its parent.
 * Shared resources are deduped so each is disposed exactly once.
 * @returns {{geometries:number, materials:number, textures:number, skeletons:number}}
 */
export function deepDispose(root) {
  if (!root) return { geometries: 0, materials: 0, textures: 0, skeletons: 0 };

  const geometries = new Set();
  const materials = new Set();
  const textures = new Set();
  const skeletons = new Set();

  root.traverse((obj) => {
    if (obj.geometry) geometries.add(obj.geometry);
    if (obj.material) {
      const list = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of list) if (m) materials.add(m);
    }
    // SkinnedMesh with > ~64 bones on WebGL2 allocates a float bone texture.
    if (obj.isSkinnedMesh && obj.skeleton) skeletons.add(obj.skeleton);
  });

  for (const m of materials) collectTextures(m, textures);

  geometries.forEach((g) => g.dispose());
  textures.forEach(disposeTexture);
  materials.forEach((m) => m.dispose());
  skeletons.forEach((s) => s.dispose());

  root.removeFromParent();

  return {
    geometries: geometries.size,
    materials: materials.size,
    textures: textures.size,
    skeletons: skeletons.size,
  };
}

/** Snapshot of live GPU objects, for leak checks. */
export function gpuStats(renderer) {
  const { geometries, textures } = renderer.info.memory;
  return { geometries, textures, programs: renderer.info.programs?.length ?? 0 };
}
