// Module 35 · Companion — collapsible wardrobe HUD (top-right).
// Pure DOM, no framework. Everything goes through the public API, and the HUD
// re-renders from wardrobe events, so orchestrator-driven changes show up here too.

const STYLES = `
.kai-hud{position:fixed;top:12px;right:12px;z-index:20;width:236px;max-height:calc(100vh - 24px);display:flex;flex-direction:column;
  font:12px/1.35 system-ui,-apple-system,"Segoe UI",sans-serif;color:#e8e6f0;background:rgba(18,16,26,.72);
  backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border:1px solid rgba(255,255,255,.08);border-radius:10px;
  box-shadow:0 6px 24px rgba(0,0,0,.35);overflow:hidden;transition:opacity .2s;opacity:.55}
.kai-hud:hover,.kai-hud:focus-within,.kai-hud.busy{opacity:1}
.kai-hud.collapsed{width:auto}
.kai-hud header{display:flex;align-items:center;gap:8px;padding:7px 10px;cursor:pointer;user-select:none}
.kai-hud header b{font-weight:600;letter-spacing:.02em;flex:1}
.kai-hud .dot{width:7px;height:7px;border-radius:50%;background:#6ee7a8;flex:none}
.kai-hud.busy .dot{background:transparent;border:2px solid #b9a6ff;border-top-color:transparent;width:9px;height:9px;animation:kai-spin .7s linear infinite}
.kai-hud.err .dot{background:#ff7a8a}
.kai-hud .chev{opacity:.6;transition:transform .2s}
.kai-hud.collapsed .chev{transform:rotate(-90deg)}
.kai-hud.collapsed .body{display:none}
.kai-hud .bar{height:2px;background:#b9a6ff;width:0;transition:width .15s;opacity:0}
.kai-hud.busy .bar{opacity:1}
.kai-hud .body{padding:4px 10px 10px;overflow:auto;display:flex;flex-direction:column;gap:10px}
.kai-hud label.t{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.08em;opacity:.55;margin-bottom:4px}
.kai-hud select,.kai-hud input[type=search]{width:100%;box-sizing:border-box;background:rgba(255,255,255,.06);color:inherit;
  border:1px solid rgba(255,255,255,.12);border-radius:6px;padding:5px 6px;font:inherit}
.kai-hud select option{background:#1c1a26}
.kai-hud .seg{display:flex;flex-wrap:wrap;gap:4px}
.kai-hud .seg button{flex:1 1 auto;background:rgba(255,255,255,.06);color:inherit;border:1px solid rgba(255,255,255,.1);
  border-radius:6px;padding:4px 7px;font:inherit;cursor:pointer}
.kai-hud .seg button:hover{background:rgba(255,255,255,.12)}
.kai-hud .seg button[aria-pressed=true]{background:#7c5cff;border-color:#9c84ff;color:#fff}
.kai-hud .chk{display:flex;align-items:center;gap:6px;padding:2px 0;cursor:pointer}
.kai-hud .chk input{accent-color:#8b6dff;margin:0}
.kai-hud .chk small{opacity:.45;margin-left:auto}
.kai-hud details summary{cursor:pointer;opacity:.7;font-size:11px}
.kai-hud .meshes{max-height:180px;overflow:auto;margin-top:6px}
.kai-hud .empty{opacity:.45;font-style:italic}
.kai-hud footer{padding:6px 10px;border-top:1px solid rgba(255,255,255,.06);font-size:10.5px;opacity:.6;display:flex;justify-content:space-between;gap:8px}
.kai-hud footer .msg{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.kai-hud footer .gpu{flex:none;white-space:nowrap}
.kai-hud.err footer .msg{color:#ff9aa6;opacity:1}
@keyframes kai-spin{to{transform:rotate(360deg)}}
@media (max-width:480px){.kai-hud{width:200px}}
`;

const h = (tag, props = {}, ...kids) => {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...kids.filter((k) => k != null));
  return el;
};

export function createWardrobeHUD(api, wardrobe, { container = document.body, collapsed = true, devMeshes = true } = {}) {
  if (!document.getElementById('kai-hud-css')) {
    document.head.append(h('style', { id: 'kai-hud-css', textContent: STYLES }));
  }
  const KEY = 'kai.wardrobe.hud.collapsed';
  try { const v = localStorage.getItem(KEY); if (v !== null) collapsed = v === '1'; } catch {}

  const charSel = h('select', { ariaLabel: 'Character' });
  const variants = h('div', { className: 'seg', role: 'group' });
  const layers = h('div');
  const meshFilter = h('input', { type: 'search', placeholder: 'filter meshes…' });
  const meshes = h('div', { className: 'meshes' });
  const msg = h('span', { className: 'msg', textContent: 'idle' });
  const gpu = h('span', { className: 'gpu' });
  const bar = h('div', { className: 'bar' });

  const root = h('div', { className: 'kai-hud' + (collapsed ? ' collapsed' : '') },
    h('header', { title: 'Wardrobe' },
      h('span', { className: 'dot' }), h('b', { textContent: 'Wardrobe' }), h('span', { className: 'chev', textContent: '▾' })),
    bar,
    h('div', { className: 'body' },
      h('div', {}, h('label', { className: 't', textContent: 'Character' }), charSel),
      h('div', {}, h('label', { className: 't', textContent: 'Outfit' }), variants),
      h('div', {}, h('label', { className: 't', textContent: 'Accessories' }), layers),
      devMeshes ? h('details', {}, h('summary', { textContent: 'Sub-meshes (raw)' }), h('div', { style: 'margin-top:6px' }, meshFilter), meshes) : null,
    ),
    h('footer', {}, msg, gpu),
  );
  container.append(root);

  root.querySelector('header').addEventListener('click', () => {
    root.classList.toggle('collapsed');
    try { localStorage.setItem(KEY, root.classList.contains('collapsed') ? '1' : '0'); } catch {}
  });

  const run = (p) => Promise.resolve(p).catch(() => {}); // errors surface via the 'error' event

  charSel.addEventListener('change', () => run(api.loadCharacter(charSel.value)));
  meshFilter.addEventListener('input', renderMeshes);

  function selected() {
    return wardrobe._pending ?? { characterId: wardrobe.characterId, variantId: wardrobe.variantId };
  }

  function renderCharacters() {
    const { characterId } = selected();
    charSel.replaceChildren(...api.listCatalog().map((c) =>
      h('option', { value: c.id, textContent: c.label, selected: c.id === characterId })));
  }

  function renderVariants() {
    const { characterId, variantId } = selected();
    const c = api.listCatalog().find((x) => x.id === characterId);
    variants.replaceChildren(...(c?.variants ?? []).map((v) => {
      const b = h('button', { type: 'button', textContent: v.label });
      b.setAttribute('aria-pressed', String(v.id === variantId));
      b.addEventListener('click', () => run(api.loadCharacter(characterId, v.id)));
      return b;
    }));
  }

  function renderLayers() {
    const list = api.listLayers();
    if (!list.length) { layers.replaceChildren(h('div', { className: 'empty', textContent: 'none defined' })); return; }
    layers.replaceChildren(...list.map((l) => {
      const cb = h('input', { type: 'checkbox', checked: l.on });
      cb.dataset.layer = l.id;
      cb.addEventListener('change', () => api.toggleLayer(l.id, cb.checked));
      return h('label', { className: 'chk' }, cb, h('span', { textContent: l.label }),
        h('small', { textContent: l.group ?? (l.kind === 'prop' ? 'prop' : '') }));
    }));
  }

  function renderMeshes() {
    if (!devMeshes) return;
    const q = meshFilter.value.trim().toLowerCase();
    const list = api.listSubMeshes().filter((m) => !q || m.name.toLowerCase().includes(q));
    meshes.replaceChildren(...(list.length ? list.map((m) => {
      const cb = h('input', { type: 'checkbox', checked: m.visible });
      cb.addEventListener('change', () => api.toggleSubMesh(m.name, cb.checked));
      return h('label', { className: 'chk', title: `${m.vertices} verts` }, cb,
        h('span', { textContent: m.name }), h('small', { textContent: (m.vertices / 1000).toFixed(1) + 'k' }));
    }) : [h('div', { className: 'empty', textContent: 'no meshes' })]));
  }

  function renderGpu() {
    const g = wardrobe.getState().gpu;
    gpu.textContent = `geo ${g.geometries} · tex ${g.textures}`;
    gpu.title = `${g.programs} shader programs`;
  }

  function renderAll() {
    renderCharacters(); renderVariants(); renderLayers(); renderMeshes(); renderGpu();
  }

  const on = (t, fn) => wardrobe.addEventListener(t, fn);
  on('loadstart', (e) => {
    root.classList.add('busy'); root.classList.remove('err');
    bar.style.width = '5%';
    msg.textContent = `loading ${e.detail.characterId}/${e.detail.variantId}…`;
    renderCharacters(); renderVariants();
  });
  on('progress', (e) => { if (e.detail.ratio != null) bar.style.width = `${Math.max(5, e.detail.ratio * 100)}%`; });
  on('loadend', (e) => {
    root.classList.remove('busy'); bar.style.width = '0';
    const { before, after } = e.detail.stats;
    msg.textContent = `${e.detail.characterId}/${e.detail.variantId}`;
    msg.title = `GPU geometries ${before.geometries}→${after.geometries}, textures ${before.textures}→${after.textures}`;
    renderAll();
  });
  on('vrmchange', renderAll);
  on('layerchange', (e) => {
    const cb = layers.querySelector(`input[data-layer="${CSS.escape(e.detail.layerId)}"]`);
    if (cb) cb.checked = e.detail.on;
    renderMeshes(); renderGpu();
  });
  on('error', (e) => {
    if (!wardrobe.loading) { root.classList.remove('busy'); bar.style.width = '0'; }
    root.classList.add('err');
    msg.textContent = String(e.detail.error?.message ?? e.detail.error);
    msg.title = msg.textContent;
    renderCharacters(); renderVariants();
  });
  on('catalogchange', renderAll);

  // props load async and GPU counters drift; cheap refresh while the panel is open
  const gpuTimer = setInterval(() => { if (!root.classList.contains('collapsed')) renderGpu(); }, 2000);

  renderAll();
  return { element: root, refresh: renderAll, destroy: () => { clearInterval(gpuTimer); root.remove(); } };
}
