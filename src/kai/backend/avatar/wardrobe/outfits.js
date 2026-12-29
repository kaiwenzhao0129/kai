// Module 35 · Companion — outfit sets: whole costumes worn over one body.
//
// A *set* is a costume (Manukaji 2, Dark Alice, Detective Diary, …): one GLB of
// skinned meshes converted from a Booth pack (tools/wardrobe, run on Venus),
// bound at runtime onto the loaded VRM's skeleton by bone name. So a costume
// costs its own few MB, not another 165 MB body, and switching is a GLB load,
// not a model reload.
//
// Inside a set:
//   variants — colourways (a texture swap), picked one at a time
//   parts    — the pieces (top, skirt, hat, …), each toggled on/off; parts that
//              share a `group` are alternatives (e.g. two cuts of the same top)
//
// The built-in set is the VRM's own uniform; its parts are catalog layers. Any
// other set hides those and puts its GLB on instead. Hair, ears and tail are
// not part of any set: they stay under "Hair & extras" whatever she wears.
//
// Events: setchange {setId, variantId}, partchange {partId, on}, error {error}

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { deepDispose } from './dispose.js';

const BUILTIN = 'uniform';

/** A node name as GLTFLoader stores it, so index.json can use the FBX's own. */
const norm = (name) => THREE.PropertyBinding.sanitizeNodeName(String(name ?? ''));

/**
 * The index.json key for a loaded node. GLTFLoader also de-duplicates names by
 * appending `_1`, `_2`, … - and a costume's mesh often shares its name with a
 * bone (ANEMONE's `skirt`, K-Style's `Ribbon`), so the mesh arrives as
 * `skirt_1` and an exact lookup silently misses it. Exact name first, then
 * with that suffix removed.
 */
function lookup(table, nodeName) {
  const n = norm(nodeName);
  if (n in table) return table[n];
  const base = n.replace(/_\d+$/, '');
  return base !== n && base in table ? table[base] : undefined;
}

export class OutfitSets extends EventTarget {
  /**
   * @param {import('./wardrobe.js').Wardrobe} wardrobe
   * @param {object} o
   * @param {string} o.indexUrl         sets/index.json, written by the converter
   * @param {object} o.builtin          {label, parts: [layerId…]} the VRM's own outfit
   * @param {string[]} [o.bodyMesh]     mesh(es) carrying the Shrink_* shape keys
   */
  constructor(wardrobe, { indexUrl, builtin, bodyMesh = ['Manuka_body'] }) {
    super();
    this.wardrobe = wardrobe;
    this.indexUrl = indexUrl;
    this.builtin = builtin;
    this.bodyMesh = bodyMesh;
    this.sets = { [BUILTIN]: { label: builtin.label, builtin: true, parts: {}, variants: {} } };
    this.setId = BUILTIN;
    this.variantId = null;
    this.partOn = {};
    this._builtinState = null; // temporary concealment must not rewrite a saved uniform
    this._worn = null;           // {objects:[], extraBones:[], textures:Map}
    this.body = null;            // index.body: her complete body, worn under any set
    this._body = null;           // {worn, hidden:[the VRM's own body meshes]}
    this._token = 0;
    // Extras: accessories worn over any set (a hairstyle, earrings), each on
    // or off by itself. id -> {worn, variantId, token}
    this.extras = {};
    this._extraOn = new Map();
    this._loader = new GLTFLoader();
    // Outfits are Draco-compressed (build_sets.py): a fifth of the download.
    // The decoder comes from the same three.js release the page imports.
    const draco = new DRACOLoader();
    draco.setDecoderPath(new URL('libs/draco/gltf/', import.meta.resolve('three/addons/')).href);
    this._loader.setDRACOLoader(draco);
    this._tex = new THREE.TextureLoader();
    this.ready = this._loadIndex();

    // A new body (character swap, context restore) needs the costume re-bound.
    wardrobe.addEventListener('vrmchange', () => {
      this._worn = null; // the old body's disposal took the meshes with it
      this._body = null; // and the swapped-in body with them
      if (this.setId !== BUILTIN) this.select(this.setId, this.variantId).catch(() => {});
      const wearing = [...this._extraOn.entries()];
      this._extraOn.clear();
      for (const [id, e] of wearing) this.wearExtra(id, e.variantId).catch(() => {});
    });
  }

  // ─── Extras ────────────────────────────────────────────────────────────────

  listExtras() {
    return Object.entries(this.extras).map(([id, x]) => ({
      id, label: x.label ?? id, on: this._extraOn.has(id),
      variantId: this._extraOn.get(id)?.variantId ?? null,
      variants: Object.entries(x.variants ?? {}).map(([vid, v]) => ({ id: vid, label: v.label ?? vid })),
    }));
  }

  /** Put an extra on (or switch its colour, if it is already on). */
  async wearExtra(id, variantId) {
    await this.ready;
    const extra = this.extras[id];
    if (!extra) throw new Error(`Unknown extra "${id}"`);
    const vrm = this.wardrobe.vrm;
    if (!vrm) throw new Error('no body loaded');
    variantId = variantId && extra.variants?.[variantId] ? variantId
      : this._extraOn.get(id)?.variantId ?? extra.defaultVariant ?? Object.keys(extra.variants ?? {})[0];
    const token = {};
    let state = this._extraOn.get(id);
    if (!state) {
      state = { worn: null, variantId, token };
      this._extraOn.set(id, state);
      const gltf = await this._loader.loadAsync(this._setUrl(extra, extra.file));
      if (this._extraOn.get(id) !== state || this.wardrobe.vrm !== vrm) { deepDispose(gltf.scene); return null; }
      state.worn = bindOutfit(gltf.scene, vrm, this.wardrobe._rest, shadeMaterial(vrm, extra.shade));
      // What it replaces on the body (a hairstyle hides her own hair).
      for (const mesh of extra.hides ?? []) this.wardrobe.toggleSubMesh(mesh, false);
    }
    state.token = token;
    state.variantId = variantId;
    const variant = extra.variants?.[variantId];
    if (variant) {
      const ok = await this._applyLook(state.worn, extra, variant, () => state.token === token);
      if (!ok) return null;
    }
    // Parts: the pack's own defaults, then whatever this variant says.
    const on = {};
    for (const [pid, p] of Object.entries(extra.parts ?? {})) {
      for (const m of p.meshes ?? []) on[norm(m)] = variant?.parts?.[pid] ?? p.default !== false;
    }
    for (const obj of state.worn.meshes) obj.visible = lookup(on, obj.name) ?? true;
    this._emit('extrachange', { id, on: true, variantId });
    return { id, variantId };
  }

  takeOffExtra(id) {
    const state = this._extraOn.get(id);
    if (!state) return false;
    this._extraOn.delete(id);
    if (state.worn) takeOff(state.worn);
    for (const mesh of this.extras[id]?.hides ?? []) {
      // Give back only what no other worn extra is still hiding.
      const stillHidden = [...this._extraOn.keys()].some((o) => (this.extras[o]?.hides ?? []).includes(mesh));
      if (!stillHidden) this.wardrobe.toggleSubMesh(mesh, true);
    }
    this._emit('extrachange', { id, on: false });
    return true;
  }

  toggleExtra(id, on) {
    const wearing = this._extraOn.has(id);
    const want = on === undefined ? !wearing : !!on;
    if (want && !wearing) return this.wearExtra(id);
    if (!want && wearing) return Promise.resolve(this.takeOffExtra(id));
    return Promise.resolve(want);
  }

  // ─── Public API ────────────────────────────────────────────────────────────

  // Runtime mesh references only. Converted sets replace the uniform's body.
  portraitLayers() {
    return {
      setId: this.setId,
      body: this._body?.worn.meshes ?? [],
      clothing: this._worn?.meshes ?? [],
    };
  }

  listSets() {
    return Object.entries(this.sets).map(([id, s]) => ({
      id, label: s.label ?? id,
      variants: Object.entries(s.variants ?? {}).map(([vid, v]) => ({ id: vid, label: v.label ?? vid })),
    }));
  }

  /** The current set's toggleable pieces. For the built-in set, its catalog layers. */
  listParts() {
    if (this.setId === BUILTIN) {
      const defs = this.wardrobe.layerDefs;
      return this.builtin.parts.filter((id) => defs[id]).map((id) => ({
        id, label: defs[id].label ?? id, group: defs[id].group ?? null, on: !!this.wardrobe._layerOn[id],
      }));
    }
    const set = this.sets[this.setId];
    return Object.entries(set.parts ?? {}).map(([id, p]) => ({
      id, label: p.label ?? id, group: p.group ?? null, on: !!this.partOn[id],
    }));
  }

  getState() {
    const extras = {};
    for (const [id, e] of this._extraOn) extras[id] = e.variantId;
    return { setId: this.setId, variantId: this.variantId, parts: { ...this.partOn }, extras };
  }

  async select(setId, variantId) {
    await this.ready;
    const set = this.sets[setId];
    if (!set) throw new Error(`Unknown outfit set "${setId}"`);
    const vrm = this.wardrobe.vrm;
    if (!vrm) throw new Error('no body loaded');
    const token = ++this._token;

    if (setId === BUILTIN) {
      this._takeOff();
      this._wearBody(false);
      this._showBuiltin(true);
      this._shrink(null);
      this.setId = BUILTIN; this.variantId = null; this.partOn = {};
      this._emit('setchange', this.getState());
      return this.getState();
    }

    variantId = variantId && set.variants?.[variantId] ? variantId
      : (setId === this.setId && this.variantId) || set.defaultVariant || Object.keys(set.variants ?? {})[0] || null;

    if (setId !== this.setId || !this._worn) {
      const gltf = await this._loader.loadAsync(this._setUrl(set, set.file));
      if (token !== this._token || this.wardrobe.vrm !== vrm) { deepDispose(gltf.scene); return null; }
      this._takeOff();
      await this._wearBody(true);
      if (token !== this._token || this.wardrobe.vrm !== vrm) { deepDispose(gltf.scene); return null; }
      this._worn = bindOutfit(gltf.scene, vrm, this.wardrobe._rest, costumeMaterial(vrm));
      this._showBuiltin(false);
      this._shrink(set.shrink);
      this.setId = setId;
      this.partOn = {};
      for (const [id, p] of Object.entries(set.parts ?? {})) this.partOn[id] = p.default !== false;
      this._enforceGroups();
    }
    await this._applyVariant(set, variantId, token);
    if (token !== this._token) return null;
    this.variantId = variantId;
    this._applyParts();
    this._emit('setchange', this.getState());
    return this.getState();
  }

  setVariant(variantId) { return this.select(this.setId, variantId); }

  /** Toggle a piece of the current set; `on` omitted = flip. */
  togglePart(partId, on) {
    if (this.setId === BUILTIN) return this.wardrobe.toggleLayer(partId, on);
    const part = this.sets[this.setId]?.parts?.[partId];
    if (!part) return false;
    const next = on === undefined ? !this.partOn[partId] : !!on;
    this.partOn[partId] = next;
    if (next && part.group) {
      for (const [id, p] of Object.entries(this.sets[this.setId].parts)) {
        if (id !== partId && p.group === part.group) this.partOn[id] = false;
      }
    }
    this._applyParts();
    this._emit('partchange', { partId, on: next });
    return next;
  }

  // ─── Internals ─────────────────────────────────────────────────────────────

  async _loadIndex() {
    try {
      const res = await fetch(this.indexUrl, { cache: 'no-cache' });
      if (!res.ok) return; // no converted sets yet: only the built-in outfit
      const index = await res.json();
      this._base = new URL('.', new URL(this.indexUrl, location.href)).href;
      for (const [id, s] of Object.entries(index.sets ?? {})) this.sets[id] = { ...s, _dir: `${this._base}${id}/` };
      if (index.body) this.body = { ...index.body, _dir: `${this._base}_body/` };
      for (const [id, x] of Object.entries(index.extras ?? {})) {
        this.extras[id] = { ...x, _dir: `${this._base}_extras/${id}/` };
      }
      this._emit('catalogchange', {});
    } catch (error) {
      this._emit('error', { error });
    }
  }

  /** A set's file URL. `?v=` follows the build, because model files are
   * served with a week's max-age and a rebuilt set keeps its file names. */
  _setUrl(set, file) {
    const url = new URL(file, set._dir);
    if (set.version) url.searchParams.set('v', set.version);
    return url.href;
  }

  /**
   * Her complete body under any set, or back to the VRM's own.
   *
   * MANUKA.vrm was exported with the skin under her uniform deleted: the lower
   * legs are two seam strips, so a bikini showed no legs at all. The uniform
   * hides that skin anyway and keeps the VRM body; every other set wears the
   * whole body converted from the pack's FBX (`build_sets.py body`), shaded
   * with her own skin material. It keeps the `Shrink_*` keys, so `_shrink`
   * fits it under cloth exactly as before.
   */
  async _wearBody(on) {
    const vrm = this.wardrobe.vrm;
    if (!on || !this.body) {
      if (this._body) {
        takeOff(this._body.worn);
        for (const m of this._body.hidden) m.visible = true;
        this._body = null;
      }
      return;
    }
    if (this._body || !vrm) return;
    const gltf = await this._loader.loadAsync(this._setUrl(this.body, this.body.file));
    if (this.wardrobe.vrm !== vrm || this._body) { deepDispose(gltf.scene); return; }
    const own = [];
    vrm.scene.traverse((m) => { if (m.isMesh && m.name === this.body.mesh) own.push(m); });
    const skin = own.map((m) => [m.material].flat()[0]).find(Boolean) ?? null;
    const worn = bindOutfit(gltf.scene, vrm, this.wardrobe._rest, skin);
    for (const m of own) m.visible = false;
    this._body = { worn, hidden: own };
  }

  _showBuiltin(show) {
    if (!show) {
      if (!this._builtinState) this._builtinState = Object.fromEntries(
        this.builtin.parts.map((id) => [id, !!this.wardrobe._layerOn[id]]));
    }
    for (const id of this.builtin.parts) {
      if (this.wardrobe.layerDefs[id]) this.wardrobe._setLayer(id,
        show ? (this._builtinState?.[id] ?? !!this.wardrobe._layerOn[id]) : false);
    }
    if (show) this._builtinState = null;
  }

  /** Pull the body in under the costume so skin does not poke through cloth. */
  _shrink(keys) {
    const vrm = this.wardrobe.vrm;
    if (!vrm) return;
    vrm.scene.traverse((m) => {
      if (!m.morphTargetDictionary || !this.bodyMesh.some((n) => (m.name + (m.parent?.name ?? '')).includes(n))) return;
      for (const [key, i] of Object.entries(m.morphTargetDictionary)) {
        if (!key.startsWith('Shrink_')) continue;
        if (key === 'Shrink_stocking (default)') continue; // the model's own default, left alone
        m.morphTargetInfluences[i] = keys?.[key] ?? 0;
      }
    });
  }

  async _applyVariant(set, variantId, token) {
    const variant = set.variants?.[variantId];
    if (!variant || !this._worn) return;
    const done = await this._applyLook(this._worn, set, variant, () => token === this._token);
    if (!done) return;
    // A variant may also fix which cut of a part is worn (e.g. the fuller top).
    for (const [id, on] of Object.entries(variant.parts ?? {})) this.partOn[id] = on;
    this._enforceGroups();
  }

  /**
   * A variant's textures and shape keys onto worn meshes (a set's or an
   * extra's). Returns false if `current()` goes false while textures load.
   *
   * `textures`: {meshName|"*": file | [file per material slot]}; glTF UVs want
   * flipY=false. `shapes`: {meshName: {shape key: 0..1}} - how the pack fits
   * each garment (K-Style's fit to Manuka, a shirt tucked in or out); a listed
   * mesh is reset first so switching variant releases the last one's shapes.
   */
  async _applyLook(worn, set, variant, current) {
    const wanted = {};
    for (const [k, v] of Object.entries(variant.textures ?? {})) wanted[norm(k)] = v;
    const load = async (file) => {
      const url = this._setUrl(set, file);
      let tex = worn.textures.get(url);
      if (!tex) {
        tex = await this._tex.loadAsync(url);
        tex.flipY = false;
        tex.colorSpace = THREE.SRGBColorSpace;
        worn.textures.set(url, tex);
      }
      return tex;
    };
    for (const obj of worn.meshes) {
      const entry = lookup(wanted, obj.name) ?? wanted['*'];
      if (!entry) continue;
      const files = [entry].flat();
      const prims = [];
      obj.traverse((m) => { if (m.isMesh) prims.push(m); });
      for (const m of prims) {
        const tex = await load(files[Math.min(m.userData.slot ?? 0, files.length - 1)]);
        if (!current()) return false;
        for (const mat of [m.material].flat()) {
          if ('map' in mat) mat.map = tex;
          if ('shadeMultiplyTexture' in mat) mat.shadeMultiplyTexture = tex;
          // Her costume's rim light is beige and *added*: a soft glow on her
          // light uniform, a brown haze over black cloth (Alluring, Itazura
          // Devil). Scaled by the garment's own colour, dark cloth gets none.
          if ('rimMultiplyTexture' in mat) mat.rimMultiplyTexture = tex;
          // `tone`: a colourway lit a step down - white cloth on a white
          // texture washed out its folds (Itazura's white). 1 for the rest.
          const tone = variant.tone ?? 1;
          if (mat.color) {
            mat.userData.baseColor ??= mat.color.clone();
            mat.color.copy(mat.userData.baseColor).multiplyScalar(tone);
          }
          if (mat.shadeColorFactor) {
            mat.userData.baseShade ??= mat.shadeColorFactor.clone();
            mat.shadeColorFactor.copy(mat.userData.baseShade).multiplyScalar(tone);
          }
          mat.needsUpdate = true;
        }
      }
    }
    const shapes = {};
    for (const [k, v] of Object.entries(variant.shapes ?? {})) shapes[norm(k)] = v;
    for (const obj of worn.meshes) {
      const weights = lookup(shapes, obj.name);
      if (!weights) continue;
      obj.traverse((m) => {
        if (!m.morphTargetDictionary || !m.morphTargetInfluences) return;
        m.morphTargetInfluences.fill(0);
        for (const [name, w] of Object.entries(weights)) {
          const i = m.morphTargetDictionary[name] ?? m.morphTargetDictionary[norm(name)];
          if (i !== undefined) m.morphTargetInfluences[i] = w;
        }
      });
    }
    return true;
  }

  _applyParts() {
    const set = this.sets[this.setId];
    if (!set || !this._worn) return;
    // mesh name -> is it shown; meshes no part lists stay visible.
    const table = {};
    for (const [id, p] of Object.entries(set.parts ?? {})) {
      for (const m of p.meshes ?? []) table[norm(m)] = table[norm(m)] || !!this.partOn[id];
    }
    for (const obj of this._worn.meshes) obj.visible = lookup(table, obj.name) ?? true;
    // Pieces that name the body areas they cover (`shrink` on a part) pull
    // those areas in only while worn, over the set's own `shrink`.
    const parts = Object.entries(set.parts ?? {});
    if (parts.some(([, p]) => p.shrink)) {
      const keys = { ...(set.shrink ?? {}) };
      for (const [id, p] of parts) {
        if (!this.partOn[id]) continue;
        for (const [k, v] of Object.entries(p.shrink ?? {})) keys[k] = Math.max(keys[k] ?? 0, v);
      }
      this._shrink(keys);
    }
  }

  _enforceGroups() {
    const seen = new Set();
    for (const [id, p] of Object.entries(this.sets[this.setId]?.parts ?? {})) {
      if (!p.group || !this.partOn[id]) continue;
      if (seen.has(p.group)) this.partOn[id] = false; else seen.add(p.group);
    }
  }

  _takeOff() {
    const worn = this._worn;
    this._worn = null;
    if (worn) takeOff(worn);
  }

  _emit(type, detail) { this.dispatchEvent(new CustomEvent(type, { detail })); }
}

/** Remove a bound costume or extra from the body and free what it held. */
function takeOff(worn) {
  for (const obj of worn.meshes) { obj.removeFromParent(); deepDispose(obj); }
  for (const bone of worn.extraBones) bone.removeFromParent();
  for (const tex of worn.textures.values()) tex.dispose();
}

// ─── binding a costume onto the body ─────────────────────────────────────────

/**
 * Re-skin every SkinnedMesh in `outfit` onto `vrm`'s skeleton.
 *
 * Bones are matched by name - every Manuka pack uses the base rig's names.
 * Orientation conventions are NOT assumed to match (Blender re-derives bone
 * rolls on import), so the outfit's own inverse-bind matrices are discarded:
 * each bone's inverse is rebuilt from the *body's* rest pose, which makes a
 * body bone's movement move the cloth by exactly the same world delta.
 * Placement comes from fitting the outfit's hips/head/legs onto the body's,
 * which absorbs units, axis flips and VRM0's 180° turn in one matrix.
 *
 * Bones the body lacks (skirt, ribbons, hats) come along, hung under their
 * nearest matched ancestor, and move rigidly with it.
 */
export function bindOutfit(outfit, vrm, rest, material) {
  outfit.updateMatrixWorld(true);
  const body = vrm.scene;
  body.updateMatrixWorld(true);

  const bodyBones = new Map();
  body.traverse((o) => { if (o.isBone && !bodyBones.has(o.name)) bodyBones.set(o.name, o); });
  const restWorld = (bone) => restWorldOf(bone, body, rest);

  const align = fitAlignment(outfit, bodyBones, restWorld);
  const extraRest = new Map();   // adopted bone -> its rest world matrix
  const adopted = new Map();     // outfit bone -> bone now in the body
  const extraBones = [];

  const worldRest = (bone) => extraRest.get(bone) ?? restWorld(bone);

  const adopt = (bone) => {
    if (adopted.has(bone)) return adopted.get(bone);
    const match = bodyBones.get(bone.name);
    if (match) { adopted.set(bone, match); return match; }
    // Not on the body: bring it, under the nearest ancestor that resolves.
    const parent = bone.parent?.isBone ? adopt(bone.parent) : bodyBones.get('Hips') ?? body;
    const w = align.clone().multiply(bone.matrixWorld);            // its rest world, body frame
    const local = new THREE.Matrix4().copy(worldRest(parent)).invert().multiply(w);
    bone.removeFromParent();
    local.decompose(bone.position, bone.quaternion, bone.scale);
    parent.add(bone);
    extraRest.set(bone, w);
    extraBones.push(bone);
    adopted.set(bone, bone);
    return bone;
  };

  const meshes = [];
  const skinned = [];
  outfit.traverse((o) => { if (o.isSkinnedMesh) skinned.push(o); });
  for (const mesh of skinned) {
    // Where the mesh's vertices sit in the outfit's world at bind time, read
    // from its own skeleton: boneWorld · inverseBind · bindMatrix is the same
    // for every bone at rest. Not mesh.matrixWorld - an exporter may fold a
    // unit scale into the inverse-bind matrices instead (the earrings did, and
    // landed 1000x too far out while hair and outfits happened to be fine).
    const bone0 = mesh.skeleton.bones[0];
    const bindSpace = bone0
      ? bone0.matrixWorld.clone().multiply(mesh.skeleton.boneInverses[0]).multiply(mesh.bindMatrix)
      : mesh.matrixWorld.clone();
    const bones = mesh.skeleton.bones.map(adopt);
    const inverses = bones.map((b) => worldRest(b).clone().invert());
    const bindMatrix = align.clone().multiply(bindSpace);
    // The node GLTFLoader names after the Blender object may be a Group of
    // primitives; keep that node so parts toggle as one.
    const node = mesh.parent && !mesh.parent.isBone && mesh.parent !== outfit
      && mesh.parent.children.every((c) => c.isMesh) ? mesh.parent : mesh;
    if (!meshes.includes(node)) meshes.push(node);
    // Attached mode (the default) cancels the mesh's own world transform, so a
    // vertex lands at  boneWorld · inverse(boneRestWorld) · bindMatrix · v  -
    // exactly its fitted rest position until a bone moves, wherever the node sits.
    mesh.bind(new THREE.Skeleton(bones, inverses), bindMatrix);
    mesh.frustumCulled = false;
    // The converter names materials "<mesh>#<slot>": remember the slot, so a
    // colourway can give each slot of a multi-material mesh its own texture.
    const srcName = [mesh.material].flat()[0]?.name ?? '';
    const slot = Number(srcName.split('#').pop());
    mesh.userData.slot = Number.isFinite(slot) ? slot : 0;
    if (material) {
      const src = [mesh.material].flat()[0];
      const mat = material.clone();
      if (src?.map) {
        mat.map = src.map;
        if ('shadeMultiplyTexture' in mat) mat.shadeMultiplyTexture = src.map;
        if ('rimMultiplyTexture' in mat) mat.rimMultiplyTexture = src.map; // see the swap above
      }
      mat.side = THREE.DoubleSide;
      mat.transparent = false;
      mat.alphaTest = 0.5;
      // MToon keeps its own copy of the threshold and a clone does not sync it:
      // left at 0, nothing was ever cut out, and the Succubus tattoo drew as
      // the solid block of its texture (2026-09-29).
      if (mat.uniforms?.alphaTest) mat.uniforms.alphaTest.value = mat.alphaTest;
      mat.needsUpdate = true;
      mesh.material = mat;
      src?.dispose(); // its texture lives on in `mat`
    }
  }
  // Bind matrices were computed from the outfit's world, so only now move the
  // nodes into the body (where they are disposed with it).
  for (const node of meshes) { node.removeFromParent(); body.add(node); }
  deepDispose(outfit); // what is left: the outfit's own (now empty) armature
  return { meshes, extraBones, textures: new Map() };
}

/** A bone's rest-pose world matrix, from the local matrices the wardrobe
 * captured before the idle pose moved anything. */
function restWorldOf(bone, root, rest) {
  const chain = [];
  for (let o = bone; o && o !== root; o = o.parent) chain.push(o);
  const m = new THREE.Matrix4().copy(root.matrixWorld);
  for (let i = chain.length - 1; i >= 0; i--) {
    const local = rest?.get(chain[i]) ?? chain[i].matrix;
    m.multiply(local);
  }
  return m;
}

/** Similarity transform taking the outfit's rest skeleton onto the body's. */
function fitAlignment(outfit, bodyBones, restWorld) {
  const outBones = new Map();
  outfit.traverse((o) => { if (o.isBone && !outBones.has(o.name)) outBones.set(o.name, o); });
  const pick = (names) => names.find((n) => outBones.has(n) && bodyBones.has(n));
  const hips = pick(['Hips', 'hips', 'J_Bip_C_Hips']);
  const head = pick(['Head', 'head', 'J_Bip_C_Head', 'Neck', 'Chest']);
  const legL = pick(['UpperLeg_L', 'Upper_Leg_L', 'LeftUpperLeg', 'J_Bip_L_UpperLeg', 'Leg_L']);
  const legR = pick(['UpperLeg_R', 'Upper_Leg_R', 'RightUpperLeg', 'J_Bip_R_UpperLeg', 'Leg_R']);
  if (!hips || !head) return new THREE.Matrix4(); // nothing to fit against; trust the file
  const P = (m) => new THREE.Vector3().setFromMatrixPosition(m);
  const og = (n) => P(outBones.get(n).matrixWorld);
  const bv = (n) => P(restWorld(bodyBones.get(n)));

  const frame = (h, up, l, r) => {
    const y = up.clone().sub(h).normalize();
    const x = l && r ? l.clone().sub(r) : new THREE.Vector3(1, 0, 0);
    x.addScaledVector(y, -x.dot(y)).normalize();
    const z = new THREE.Vector3().crossVectors(x, y);
    return new THREE.Matrix4().makeBasis(x, y, z);
  };
  const Fo = frame(og(hips), og(head), legL && og(legL), legR && og(legR));
  const Fb = frame(bv(hips), bv(head), legL && bv(legL), legR && bv(legR));
  const scale = bv(head).distanceTo(bv(hips)) / og(head).distanceTo(og(hips));
  const R = Fb.clone().multiply(Fo.clone().transpose());

  return new THREE.Matrix4()
    .makeTranslation(bv(hips))
    .multiply(R)
    .multiply(new THREE.Matrix4().makeScale(scale, scale, scale))
    .multiply(new THREE.Matrix4().makeTranslation(og(hips).negate()));
}

/** Her own costume material, so a set shades like the uniform she shipped in. */
function costumeMaterial(vrm) {
  return shadeMaterial(vrm, 'costume');
}

/** One of her MToon materials by name fragment (`costume`, `hair`), so an
 * extra shades like the part of her it sits with. */
function shadeMaterial(vrm, kind = 'costume') {
  const want = new RegExp(kind, 'i');
  let found = null;
  vrm.scene.traverse((m) => {
    if (found || !m.isMesh) return;
    for (const mat of [m.material].flat()) {
      if (want.test(mat?.name ?? '') && !/outline/i.test(mat.name)) { found = mat; return; }
    }
  });
  return found ?? (kind === 'costume' ? null : shadeMaterial(vrm, 'costume'));
}
