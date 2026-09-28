// Module 35 · Companion — Wardrobe: VRM lifecycle, hot-swap, layer toggling.
//
// Ownership model
//   Host owns:      renderer, scene, camera, lights, render loop, idle/mood controllers.
//   Wardrobe owns:  the current VRM (+ props), and swaps it inside `wardrobe.root`.
// Host code must read `wardrobe.vrm` each frame (never cache it) and call
// `wardrobe.update(delta)` instead of `vrm.update(delta)`.
//
// Events (EventTarget, payload on e.detail):
//   loadstart  {characterId, variantId}
//   progress   {ratio}                    0..1, or null if size unknown
//   vrmchange  {vrm, previous, state}     fired synchronously BEFORE the new model's first frame
//   loadend    {characterId, variantId, stats}
//   layerchange{layerId, on}
//   error      {error, characterId, variantId}

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';
import { deepDispose, gpuStats } from './dispose.js';
import { prepareCatalog, registerPack, loadPack, resolveLayerDefs } from './catalog.js';

const DEG = THREE.MathUtils.DEG2RAD;

export class Wardrobe extends EventTarget {
  /**
   * @param {object} o
   * @param {THREE.WebGLRenderer} o.renderer
   * @param {THREE.Scene} o.scene
   * @param {THREE.Camera} o.camera
   * @param {object} o.catalog             AVATAR_CATALOG
   * @param {THREE.Object3D} [o.lookAtTarget]  default gaze target for new models (usually the camera)
   * @param {'overlap'|'sequential'} [o.swapStrategy]
   *        overlap:    old model stays visible while the new one loads (both resident briefly)
   *        sequential: old model is freed BEFORE fetching — lowest peak VRAM, shows veil during load
   * @param {{ms:number,color?:string}|false} [o.transition]  veil fade; false = hard cut
   * @param {(loader:GLTFLoader)=>void} [o.configureLoader]   e.g. register Meshopt/KTX2
   */
  constructor({
    renderer, scene, camera, catalog, lookAtTarget = camera,
    swapStrategy = 'overlap', transition = { ms: 180 }, configureLoader,
  }) {
    super();
    this.renderer = renderer;
    this.scene = scene;
    this.camera = camera;
    this.catalog = prepareCatalog(catalog);
    this.lookAtTarget = lookAtTarget;
    this.swapStrategy = swapStrategy;
    this.transition = transition;

    /** Stable parent for every avatar; position/rotate THIS, not vrm.scene. */
    this.root = new THREE.Group();
    this.root.name = 'KaiAvatarRoot';
    scene.add(this.root);

    this.vrm = null;
    this.characterId = null;
    this.variantId = null;
    this.layerDefs = {};
    this.loading = false;

    this._rig = null;                 // wrapper group (per-character transform) holding vrm.scene
    this._layerOn = {};               // effective on/off for the current model
    this._userLayers = new Map();     // characterId → {layerId: bool}   explicit toggles, survive outfit swaps
    this._meshOverrides = new Map();  // file → Map(meshName → bool)     raw toggleSubMesh() calls
    this._props = new Map();          // layerId → {object?, promise, token}
    this._loadToken = 0;
    this._pending = null;

    this._loader = new GLTFLoader();
    this._loader.register((parser) => new VRMLoaderPlugin(parser));
    configureLoader?.(this._loader);
    this._propLoader = new GLTFLoader();
    configureLoader?.(this._propLoader);

    this._veil = transition ? this._createVeil() : null;
    this._bindContextLoss();
  }

  // ─── Public API ────────────────────────────────────────────────────────────

  /** Per-frame. Call from the host loop in place of vrm.update(delta). */
  update(delta) {
    this.vrm?.update(delta);
  }

  /**
   * Load a character/outfit. Rapid repeated calls are safe: only the latest wins,
   * superseded downloads are disposed on arrival.
   * @returns {Promise<VRM|null>} null if superseded by a newer call
   */
  async loadCharacter(characterId, variantId, { force = false } = {}) {
    const character = this.catalog.characters[characterId];
    if (!character) throw new Error(`Unknown character "${characterId}"`);
    variantId ??= characterId === this.characterId ? this.variantId : character.defaultVariant;
    const variant = character.variants[variantId];
    if (!variant) throw new Error(`Unknown variant "${characterId}/${variantId}"`);

    if (!force && !this.loading && characterId === this.characterId && variantId === this.variantId) {
      return this.vrm;
    }

    const token = ++this._loadToken;
    const isCurrent = () => token === this._loadToken;
    this.loading = true;
    this._pending = { characterId, variantId };
    this._emit('loadstart', { characterId, variantId });

    const state = this.captureState();
    const statsBefore = gpuStats(this.renderer);

    try {
      if (this.swapStrategy === 'sequential' && this.vrm) {
        await this._veilTo(1);
        if (!isCurrent()) return null;
        this._unmountCurrent();
      }

      const gltf = await this._loader.loadAsync(variant.file, (e) => {
        if (isCurrent()) this._emit('progress', { ratio: e.lengthComputable ? e.loaded / e.total : null });
      });
      if (!isCurrent()) { deepDispose(gltf.scene); return null; }

      const vrm = gltf.userData.vrm;
      if (!vrm) { deepDispose(gltf.scene); throw new Error(`${variant.file} is not a VRM`); }

      const rig = this._prepare(vrm, character);
      const layerDefs = resolveLayerDefs(this.catalog, characterId, variantId);
      const layerOn = this._resolveLayerStates(characterId, variant, layerDefs, vrm);

      // Apply layer visibility before the first frame so hidden accessories never flash.
      this._applyMeshLayers(vrm, layerDefs, layerOn);
      this._applyMeshOverrides(vrm, variant.file);

      // Pre-compile shaders (incl. hidden layers, so toggling later is hitch-free) while the
      // old model is still on screen, lit by the main scene's lights. Big win on iGPUs.
      try { await this.renderer.compileAsync?.(rig, this.camera, this.scene); } catch { /* optional */ }
      if (!isCurrent()) { deepDispose(rig); return null; }

      if (this.swapStrategy === 'overlap' && this.vrm) await this._veilTo(1);
      if (!isCurrent()) { deepDispose(rig); return null; }

      // ── atomic swap (single task, no frame renders in between) ──
      const previous = { characterId: this.characterId, variantId: this.variantId, vrm: this.vrm };
      this._unmountCurrent();
      this.root.add(rig);
      this.vrm = vrm;
      this._rig = rig;
      this.characterId = characterId;
      this.variantId = variantId;
      this.layerDefs = layerDefs;
      this._layerOn = layerOn;
      this.loading = false;
      this._pending = null;

      this._restoreState(vrm, state);
      // The rest pose, captured while it still IS the rest pose: outfit sets
      // (outfits.js) bind their cloth against it, long after the idle pose and
      // spring bones have moved every bone.
      this._rest = captureRest(vrm.scene);
      // Mood/idle controllers re-bind + snap here. Bones are still at rest at this point,
      // so hosts can capture rest rotations; the carried-over pose is applied right after.
      this._emit('vrmchange', { vrm, previous, state });
      this._restorePose(vrm, state);
      vrm.update(0);                                      // bake expressions/lookAt into the first frame
      vrm.springBoneManager?.reset();                     // hair/skirt start at rest, no whip-in

      this._attachPropLayers();
      await this._veilTo(0);

      const stats = { before: statsBefore, after: gpuStats(this.renderer) };
      this._emit('loadend', { characterId, variantId, stats });
      return vrm;
    } catch (error) {
      if (isCurrent()) {
        this.loading = false;
        this._pending = null;
        this._emit('error', { error, characterId, variantId });
        // Sequential mode already freed the old model — put it back rather than leave Kai blank.
        if (!this.vrm && state?.characterId) {
          this.loadCharacter(state.characterId, state.variantId, { force: true }).catch(() => this._veilTo(0));
        } else {
          this._veilTo(0);
        }
      }
      throw error;
    }
  }

  /** Same character, different outfit. */
  setVariant(variantId) {
    return this.loadCharacter(this.characterId, variantId);
  }

  /**
   * Toggle a catalog layer (mesh group or prop). `state` omitted = flip.
   * Safe during a load: the choice is remembered and applied to the incoming model.
   */
  toggleLayer(layerId, state) {
    const charId = this._pending?.characterId ?? this.characterId;
    if (!charId) return false;
    const user = this._userLayersFor(charId);
    const current = this._layerOn[layerId] ?? user[layerId] ?? false;
    const on = state === undefined ? !current : !!state;
    user[layerId] = on;

    const def = this.layerDefs[layerId];
    if (!def || this.loading) return on; // queued for the incoming model

    if (on && def.group) {
      for (const [id, other] of Object.entries(this.layerDefs)) {
        if (id !== layerId && other.group === def.group && this._layerOn[id]) {
          user[id] = false;
          this._setLayer(id, false);
        }
      }
    }
    this._setLayer(layerId, on);
    return on;
  }

  /**
   * Raw sub-mesh visibility by node name (no catalog entry needed).
   * Accepts exact names, glTF-sanitised names, or "/regex/flags".
   * Remembered per model file so it re-applies after reloading that file.
   * @returns {number} how many nodes matched
   */
  toggleSubMesh(meshName, isVisible) {
    if (!this.vrm) return 0;
    const nodes = findNodes(this.vrm.scene, [meshName]);
    const visible = isVisible ?? !(nodes[0]?.visible ?? true);
    nodes.forEach((n) => { n.visible = visible; });

    const file = this._currentFile();
    if (!this._meshOverrides.has(file)) this._meshOverrides.set(file, new Map());
    this._meshOverrides.get(file).set(meshName, visible);
    if (!nodes.length) console.warn(`[Wardrobe] toggleSubMesh: no node matches "${meshName}"`);
    return nodes.length;
  }

  /** Discover toggleable sub-meshes in the current model (use to author catalog layers). */
  listSubMeshes() {
    if (!this.vrm) return [];
    const out = new Map();
    this.vrm.scene.traverse((o) => {
      if (!o.isMesh) return;
      // GLTFLoader splits multi-primitive meshes into a Group of Meshes; the Group carries the name.
      const p = o.parent;
      const node = p && p !== this.vrm.scene && !p.isBone && p.children.every((c) => c.isMesh) && p.name ? p : o;
      if (!out.has(node.name)) {
        let verts = 0;
        node.traverse((m) => { if (m.isMesh) verts += m.geometry.attributes.position?.count ?? 0; });
        out.set(node.name, { name: node.name, visible: node.visible, vertices: verts });
      }
    });
    return [...out.values()];
  }

  /** Snapshot of the transferable avatar state. */
  captureState() {
    const vrm = this.vrm;
    if (!vrm) return null;
    const expressions = {};
    for (const exp of vrm.expressionManager?.expressions ?? []) {
      expressions[exp.expressionName] = exp.weight;
    }
    return {
      characterId: this.characterId,
      variantId: this.variantId,
      expressions,
      pose: vrm.humanoid?.getNormalizedPose?.() ?? null,
      lookAtTarget: vrm.lookAt?.target ?? null,
      layers: { ...this._layerOn },
    };
  }

  /** Serializable summary for the orchestrator / HUD. */
  getState() {
    return {
      characterId: this.characterId,
      variantId: this.variantId,
      loading: this.loading,
      pending: this._pending,
      layers: { ...this._layerOn },
      gpu: gpuStats(this.renderer),
    };
  }

  listCatalog() {
    return Object.entries(this.catalog.characters).map(([id, c]) => ({
      id, label: c.label ?? id, defaultVariant: c.defaultVariant,
      variants: Object.entries(c.variants).map(([vid, v]) => ({ id: vid, label: v.label ?? vid })),
    }));
  }

  registerPack(pack) { registerPack(this.catalog, pack); this._emit('catalogchange', {}); }
  async loadPack(url) { await loadPack(this.catalog, url); this._emit('catalogchange', {}); }

  /** Full teardown (page unload / module shutdown). */
  dispose() {
    this._loadToken++;
    this._unmountCurrent();
    this.root.removeFromParent();
    this._veil?.remove();
    this._unbindContextLoss?.();
  }

  // ─── Internals ─────────────────────────────────────────────────────────────

  _prepare(vrm, character) {
    const scene = vrm.scene;
    VRMUtils.removeUnnecessaryVertices(scene);
    (VRMUtils.combineSkeletons ?? VRMUtils.removeUnnecessaryJoints)?.(scene);
    VRMUtils.rotateVRM0(vrm);
    scene.traverse((o) => { o.frustumCulled = false; }); // skinned bounds are rest-pose; avoid popping

    const rig = new THREE.Group();
    rig.name = 'KaiAvatarRig';
    const t = character.transform;
    if (t?.position) rig.position.fromArray(t.position);
    if (t?.rotationY) rig.rotation.y = t.rotationY * DEG;
    if (t?.scale) rig.scale.setScalar(t.scale);
    rig.add(scene);
    return rig;
  }

  _unmountCurrent() {
    if (!this.vrm) return;
    for (const id of [...this._props.keys()]) this._detachProp(id);
    deepDispose(this._rig ?? this.vrm.scene);
    this.vrm = null;
    this._rig = null;
    // Free cached render lists that still reference the old objects.
    this.renderer.renderLists?.dispose();
  }

  _restoreState(vrm, state) {
    vrm.lookAt && (vrm.lookAt.target = state?.lookAtTarget ?? this.lookAtTarget ?? null);
    if (!state) return;
    const em = vrm.expressionManager;
    if (em) for (const [name, w] of Object.entries(state.expressions)) {
      if (em.getExpression(name)) em.setValue(name, w);
    }
  }

  /** Carry the current idle pose over so there's no T-pose flash on the first frame. */
  _restorePose(vrm, state) {
    if (state?.pose && vrm.humanoid?.setNormalizedPose) {
      try { vrm.humanoid.setNormalizedPose(state.pose); } catch { /* rig mismatch */ }
    }
  }

  _userLayersFor(charId) {
    if (!this._userLayers.has(charId)) this._userLayers.set(charId, {});
    return this._userLayers.get(charId);
  }

  /**
   * explicit user toggle (this character, any outfit) > outfit default > layer default
   * > whatever the model file itself has visible (Booth exports often ship parts hidden).
   */
  _resolveLayerStates(charId, variant, defs, vrm) {
    const user = this._userLayersFor(charId);
    const on = {};
    for (const [id, def] of Object.entries(defs)) {
      on[id] = user[id] ?? variant.defaults?.[id] ?? def.default
        ?? (def.meshes ? findNodes(vrm.scene, def.meshes).some((n) => n.visible) : false);
    }
    const seen = new Set(); // enforce exclusive groups: first enabled wins
    for (const [id, def] of Object.entries(defs)) {
      if (!def.group || !on[id]) continue;
      if (seen.has(def.group)) on[id] = false; else seen.add(def.group);
    }
    return on;
  }

  _applyMeshLayers(vrm, defs, on) {
    for (const [id, def] of Object.entries(defs)) {
      if (def.meshes) applyMeshLayer(vrm, def, on[id]);
    }
  }

  _applyMeshOverrides(vrm, file) {
    for (const [name, vis] of this._meshOverrides.get(file) ?? []) {
      findNodes(vrm.scene, [name]).forEach((n) => { n.visible = vis; });
    }
  }

  _setLayer(id, on) {
    const def = this.layerDefs[id];
    this._layerOn[id] = on;
    if (def.meshes) applyMeshLayer(this.vrm, def, on);
    if (def.prop) on ? this._attachProp(id) : this._detachProp(id);
    this._emit('layerchange', { layerId: id, on });
  }

  _attachPropLayers() {
    for (const [id, def] of Object.entries(this.layerDefs)) {
      if (def.prop && this._layerOn[id]) this._attachProp(id);
    }
  }

  _attachProp(id) {
    if (this._props.has(id)) return;
    const def = this.layerDefs[id].prop;
    const vrm = this.vrm;
    const entry = { object: null };
    this._props.set(id, entry);

    entry.promise = this._propLoader.loadAsync(def.url).then((gltf) => {
      // Detached or model swapped while downloading → discard.
      if (this._props.get(id) !== entry || this.vrm !== vrm) { deepDispose(gltf.scene); return; }
      const bone = def.space === 'raw'
        ? vrm.humanoid.getRawBoneNode(def.bone)
        : vrm.humanoid.getNormalizedBoneNode(def.bone);
      if (!bone) { deepDispose(gltf.scene); console.warn(`[Wardrobe] prop "${id}": no bone "${def.bone}"`); return; }

      const holder = new THREE.Group();
      holder.name = `prop:${id}`;
      // Normalized bones share VRM1 axes; VRM0 models were rotated 180° so flip the offset back.
      if (def.space !== 'raw' && vrm.meta?.metaVersion === '0') holder.rotation.y = Math.PI;
      const obj = gltf.scene;
      if (def.position) obj.position.fromArray(def.position);
      if (def.rotation) obj.rotation.set(...def.rotation.map((d) => d * DEG));
      if (def.scale != null) Array.isArray(def.scale) ? obj.scale.fromArray(def.scale) : obj.scale.setScalar(def.scale);
      holder.add(obj);
      bone.add(holder);
      entry.object = holder;
    }).catch((error) => {
      this._props.delete(id);
      this._emit('error', { error, layerId: id });
    });
  }

  _detachProp(id) {
    const entry = this._props.get(id);
    if (!entry) return;
    this._props.delete(id);
    if (entry.object) deepDispose(entry.object); // unresolved loads self-dispose on arrival
  }

  _currentFile() {
    return this.catalog.characters[this.characterId]?.variants[this.variantId]?.file;
  }

  _emit(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail }));
  }

  // ── transition veil ──
  _createVeil() {
    const canvas = this.renderer.domElement;
    const host = canvas.parentElement ?? document.body;
    if (getComputedStyle(host).position === 'static') host.style.position = 'relative';
    const veil = document.createElement('div');
    veil.className = 'kai-wardrobe-veil';
    Object.assign(veil.style, {
      position: 'absolute', inset: '0', pointerEvents: 'none', opacity: '0', zIndex: '5',
      transition: `opacity ${this.transition.ms}ms ease`,
    });
    host.appendChild(veil);
    return veil;
  }

  _veilTo(opacity) {
    const veil = this._veil;
    if (!veil || +veil.style.opacity === opacity) return Promise.resolve();
    const bg = this.scene.background;
    veil.style.background = this.transition.color
      ?? (bg?.isColor ? `#${bg.getHexString()}` : getComputedStyle(document.body).backgroundColor);
    veil.style.opacity = String(opacity);
    return new Promise((r) => setTimeout(r, this.transition.ms));
  }

  // ── WebGL context loss (driver reset, iGPU memory pressure) ──
  _bindContextLoss() {
    const canvas = this.renderer.domElement;
    const lost = (e) => { e.preventDefault(); console.warn('[Wardrobe] WebGL context lost'); };
    const restored = () => {
      console.warn('[Wardrobe] WebGL context restored — reloading avatar');
      if (this.characterId) this.loadCharacter(this.characterId, this.variantId, { force: true }).catch(() => {});
    };
    canvas.addEventListener('webglcontextlost', lost);
    canvas.addEventListener('webglcontextrestored', restored);
    this._unbindContextLoss = () => {
      canvas.removeEventListener('webglcontextlost', lost);
      canvas.removeEventListener('webglcontextrestored', restored);
    };
  }
}

// ─── helpers ───────────────────────────────────────────────────────────────

/** Every node's local transform, as a Matrix4, keyed by the node. */
function captureRest(root) {
  const rest = new Map();
  root.traverse((o) => {
    rest.set(o, new THREE.Matrix4().compose(o.position, o.quaternion, o.scale));
  });
  return rest;
}

function toMatcher(p) {
  if (p instanceof RegExp) return (n) => p.test(n);
  const re = /^\/(.+)\/([a-z]*)$/.exec(p); // "/regex/flags" (JSON packs can't hold RegExp)
  if (re) { const r = new RegExp(re[1], re[2]); return (n) => r.test(n); }
  const sanitized = THREE.PropertyBinding.sanitizeNodeName(p);
  // GLTFLoader de-duplicates names by appending _1, _2, …
  const dup = new RegExp(`^(${escapeRe(p)}|${escapeRe(sanitized)})(_\\d+)?$`);
  return (n) => dup.test(n);
}

function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

function findNodes(root, patterns) {
  const matchers = patterns.map(toMatcher);
  const out = [];
  root.traverse((o) => {
    if (o.isBone || !o.name) return;
    if (matchers.some((m) => m(o.name))) out.push(o);
  });
  return out;
}

function applyMeshLayer(vrm, def, on) {
  findNodes(vrm.scene, def.meshes).forEach((n) => { n.visible = on; });
  for (const [meshName, keys] of Object.entries(def.shapeKeys ?? {})) {
    for (const node of findNodes(vrm.scene, [meshName])) {
      node.traverse((m) => {
        if (!m.morphTargetDictionary) return;
        for (const [key, w] of Object.entries(keys)) {
          const i = m.morphTargetDictionary[key];
          if (i !== undefined) m.morphTargetInfluences[i] = on ? w : 0;
        }
      });
    }
  }
}
