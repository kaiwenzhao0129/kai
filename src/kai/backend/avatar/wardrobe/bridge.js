// Module 35 · Companion — Public API (window.KaiWardrobe) + orchestrator bridge.
//
// Wire protocol (JSON, same over WebSocket and SSE):
//   → { "type": "wardrobe.loadCharacter", "character": "manuka", "variant": "school", "id": "42" }
//   → { "type": "wardrobe.setVariant",    "variant": "street" }
//   → { "type": "wardrobe.toggleLayer",   "layer": "glasses", "state": false }   // omit state = flip
//   → { "type": "wardrobe.selectSet",     "set": "manukaji2", "variant": "b" }  // a whole costume
//   → { "type": "wardrobe.setSetVariant", "variant": "a" }                       // its colourway
//   → { "type": "wardrobe.togglePart",    "part": "heels", "state": false }      // one piece of it
//   → { "type": "wardrobe.toggleAccessory",     "accessory": "lemonhair", "state": true }
//   → { "type": "wardrobe.setAccessoryVariant", "accessory": "lemonhair", "variant": "pink" }
//   → { "type": "wardrobe.toggleSubMesh", "mesh": "Jacket", "visible": true }
//   → { "type": "wardrobe.setMood",       "mood": "teasing", "intensity": 0.8 }
//   → { "type": "wardrobe.loadPack",      "url": "./avatars/manuka/pack.json" }
//   → { "type": "wardrobe.getState" }
//   ← { "type": "wardrobe.ack",   "id": "42", "ok": true, "result": {...} }        (WebSocket / ackUrl)
//   ← { "type": "wardrobe.state", "state": {...} }                                  (pushed on every change)
// Messages whose type doesn't start with "wardrobe." are ignored, so this can share
// Kai's main socket. Or skip the bridge and call KaiWardrobe.dispatch(msg) from your own handler.

export function createWardrobeAPI(wardrobe, { expressionDriver, outfits } = {}) {
  const api = {
    // Outfit sets (outfits.js): pick a costume, a colourway, then its pieces.
    listSets: () => outfits?.listSets() ?? [],
    selectSet: (setId, variantId) => outfits?.select(setId, variantId),
    setSetVariant: (variantId) => outfits?.setVariant(variantId),
    listParts: () => outfits?.listParts() ?? [],
    togglePart: (partId, state) => outfits?.togglePart(partId, state),
    getOutfit: () => outfits?.getState() ?? null,
    // Accessories (outfits.js "extras"): worn over any set, each on or off.
    listAccessories: () => outfits?.listExtras() ?? [],
    toggleAccessory: (id, state) => outfits?.toggleExtra(id, state),
    setAccessoryVariant: (id, variantId) => outfits?.wearExtra(id, variantId),
    /** Layers that belong to no outfit - hair, ears, tail - worn with any set. */
    listExtras: () => {
      const uniform = new Set(outfits?.builtin.parts ?? []);
      return api.listLayers().filter((l) => !uniform.has(l.id));
    },
    onOutfit: (type, fn) => {
      outfits?.addEventListener(type, fn);
      return () => outfits?.removeEventListener(type, fn);
    },
    loadCharacter: (characterId, variantId) => wardrobe.loadCharacter(characterId, variantId).then(summary),
    setVariant: (variantId) => wardrobe.setVariant(variantId).then(summary),
    toggleLayer: (layerName, state) => wardrobe.toggleLayer(layerName, state),
    toggleSubMesh: (meshName, isVisible) => wardrobe.toggleSubMesh(meshName, isVisible),
    listSubMeshes: () => wardrobe.listSubMeshes(),
    listCatalog: () => wardrobe.listCatalog(),
    listLayers: () => Object.entries(wardrobe.layerDefs).map(([id, d]) => ({
      id, label: d.label ?? id, group: d.group ?? null, kind: d.prop ? 'prop' : 'mesh', on: !!wardrobe._layerOn[id],
    })),
    getState: () => ({
      ...wardrobe.getState(),
      outfit: outfits?.getState() ?? null,
      mood: expressionDriver?.mood ?? null,
    }),
    setMood: (mood, intensity) => expressionDriver?.setMood(mood, intensity),
    registerPack: (pack) => wardrobe.registerPack(pack),
    loadPack: (url) => wardrobe.loadPack(url),
    on: (type, fn) => { wardrobe.addEventListener(type, fn); return () => wardrobe.removeEventListener(type, fn); },

    /** Single entry point for orchestrator commands. Never throws; returns an ack object. */
    async dispatch(msg) {
      if (typeof msg === 'string') msg = JSON.parse(msg);
      const action = (msg.action ?? msg.type ?? '').replace(/^wardrobe[.:]/, '');
      const handler = COMMANDS[action];
      if (!handler) return { type: 'wardrobe.ack', id: msg.id, ok: false, error: `unknown action "${action}"` };
      try {
        const result = await handler(api, msg);
        return { type: 'wardrobe.ack', id: msg.id, ok: true, result: result ?? null };
      } catch (e) {
        return { type: 'wardrobe.ack', id: msg.id, ok: false, error: String(e?.message ?? e) };
      }
    },
  };

  function summary(vrm) {
    return vrm ? api.getState() : { superseded: true };
  }
  return api;
}

const COMMANDS = {
  selectSet: (api, m) => api.selectSet(m.set ?? m.setId, m.variant ?? m.variantId),
  setSetVariant: (api, m) => api.setSetVariant(m.variant ?? m.variantId),
  togglePart: (api, m) => api.togglePart(m.part ?? m.partId, m.state),
  toggleAccessory: (api, m) => api.toggleAccessory(m.accessory ?? m.id, m.state),
  setAccessoryVariant: (api, m) => api.setAccessoryVariant(m.accessory ?? m.id, m.variant ?? m.variantId),
  listAccessories: (api) => api.listAccessories(),
  listSets: (api) => api.listSets(),
  listParts: (api) => api.listParts(),
  loadCharacter: (api, m) => api.loadCharacter(m.character ?? m.characterId, m.variant ?? m.variantId),
  setVariant: (api, m) => api.setVariant(m.variant ?? m.variantId),
  toggleLayer: (api, m) => api.toggleLayer(m.layer ?? m.layerName, m.state),
  toggleSubMesh: (api, m) => api.toggleSubMesh(m.mesh ?? m.meshName, m.visible ?? m.isVisible),
  setMood: (api, m) => api.setMood(m.mood, m.intensity),
  loadPack: (api, m) => api.loadPack(m.url),
  getState: (api) => api.getState(),
  listCatalog: (api) => api.listCatalog(),
  listLayers: (api) => api.listLayers(),
  listSubMeshes: (api) => api.listSubMeshes(),
};

const isWardrobeMsg = (m) => m && typeof m === 'object' && /^wardrobe[.:]/.test(m.type ?? '') && m.type !== 'wardrobe.ack' && m.type !== 'wardrobe.state';

/**
 * Connect to Kai's orchestrator. Provide `ws`, `sse`, or both.
 * @param {object} api            from createWardrobeAPI
 * @param {object} o
 * @param {string} [o.ws]         ws://venus.local:8765/companion
 * @param {string} [o.sse]        http://venus.local:8000/companion/events
 * @param {string} [o.ackUrl]     SSE is one-way; POST acks/state here if given
 * @returns {() => void} disconnect
 */
export function connectOrchestrator(api, { ws, sse, ackUrl, log = console } = {}) {
  const cleanups = [];
  let socket = null;

  const send = (payload) => {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(payload));
    else if (ackUrl) fetch(ackUrl, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }).catch(() => {});
  };

  const handle = async (raw, named = false) => {
    let msg;
    try { msg = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch { return; }
    if (named && msg && !msg.type && msg.action) msg.type = `wardrobe.${msg.action}`;
    if (!isWardrobeMsg(msg)) return;
    const ack = await api.dispatch(msg);
    if (!ack.ok) log.warn('[KaiWardrobe]', ack.error, msg);
    send(ack);
  };

  // Push state so the orchestrator/LLM always knows what Kai is wearing.
  for (const type of ['loadend', 'layerchange', 'error']) {
    cleanups.push(api.on(type, (e) => send({
      type: 'wardrobe.state', event: type, state: api.getState(),
      ...(type === 'error' ? { error: String(e.detail.error?.message ?? e.detail.error) } : {}),
    })));
  }

  if (ws) {
    let retry = 500, closed = false, timer;
    const open = () => {
      socket = new WebSocket(ws);
      socket.addEventListener('open', () => { retry = 500; send({ type: 'wardrobe.hello', state: api.getState(), catalog: api.listCatalog() }); });
      socket.addEventListener('message', (e) => handle(e.data));
      socket.addEventListener('close', () => {
        if (closed) return;
        timer = setTimeout(open, retry);
        retry = Math.min(retry * 2, 15000);
      });
    };
    open();
    cleanups.push(() => { closed = true; clearTimeout(timer); socket?.close(); });
  }

  if (sse) {
    const es = new EventSource(sse); // auto-reconnects natively
    es.addEventListener('message', (e) => handle(e.data));
    es.addEventListener('wardrobe', (e) => handle(e.data, true)); // `event: wardrobe` named events
    cleanups.push(() => es.close());
  }

  return () => cleanups.forEach((fn) => fn());
}
