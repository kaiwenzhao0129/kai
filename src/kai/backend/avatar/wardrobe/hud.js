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
.kai-hud.docked{position:relative;top:auto;right:auto;width:100%;max-height:none;
  color:var(--kai-ink,#283b37);background:var(--kai-raised,#fffdf7);
  border-color:var(--kai-border,#c7b99f);opacity:1;box-sizing:border-box}
.kai-hud.docked.collapsed{background:var(--kai-raised,#fffdf7);color:var(--kai-ink,#283b37)}
.kai-hud.docked.collapsed:hover{background:var(--kai-surface,#fffaf0)}
.kai-hud.docked:not(.collapsed){position:absolute;top:calc(100% + 8px);right:0;
  width:min(320px,calc(100vw - 24px));max-height:min(70vh,650px);
  background:var(--kai-surface,#fffaf0);box-shadow:var(--kai-shadow,0 14px 34px rgba(0,0,0,.2))}
.kai-hud.docked .body{min-height:0}
.kai-hud.docked select,.kai-hud.docked input[type=search],.kai-hud.docked .seg button,
.kai-hud.docked .sets button{color:var(--kai-ink,#283b37);background:var(--kai-raised,#fffdf7);
  border-color:var(--kai-border,#c7b99f)}
.kai-hud.docked .seg button[aria-pressed=true],.kai-hud.docked .sets button[aria-pressed=true]{
  color:var(--kai-surface,#fffaf0);background:var(--kai-forest,#295d54);
  border-color:var(--kai-forest,#295d54)}
.kai-hud.docked .chk input{accent-color:var(--kai-forest,#295d54)}
/* Collapsed, it is a button - and must look like one. It used to be a 55%-opaque
   grey card with a status line, which on the home page's light panel read as a
   smudge; "where is the wardrobe?" was the result. Solid, labelled, no footer. */
.kai-hud.collapsed{opacity:1;border-radius:999px;background:rgba(24,20,38,.86);box-shadow:0 4px 14px rgba(0,0,0,.25)}
.kai-hud.collapsed footer,.kai-hud.collapsed .bar{display:none}
.kai-hud.collapsed header{padding:7px 14px 7px 12px}
.kai-hud.collapsed:hover{background:rgba(124,92,255,.92)}
.kai-hud .icon{font-size:14px;line-height:1}
.kai-hud .sets{display:flex;flex-direction:column;gap:3px}
.kai-hud .sets button{text-align:left;background:rgba(255,255,255,.04);color:inherit;border:1px solid rgba(255,255,255,.08);
  border-radius:6px;padding:5px 8px;font:inherit;cursor:pointer;display:flex;justify-content:space-between;gap:6px}
.kai-hud .sets button:hover{background:rgba(255,255,255,.1)}
.kai-hud .sets button[aria-pressed=true]{background:#7c5cff;border-color:#9c84ff;color:#fff}
.kai-hud .sets button small{opacity:.6}
.kai-hud [hidden]{display:none!important}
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
  // Outfit sets: pick a whole costume, then its colourway, then its pieces.
  const sets = h('div', { className: 'sets', role: 'group' });
  const colours = h('div', { className: 'seg', role: 'group' });
  const parts = h('div');
  const charRow = h('div', {}, h('label', { className: 't', textContent: 'Character' }), charSel);
  const modelRow = h('div', {}, h('label', { className: 't', textContent: 'Model' }), variants);
  const colourRow = h('div', {}, h('label', { className: 't', textContent: 'Colour' }), colours);
  const hasSets = !!api.listSets;
  const meshFilter = h('input', { type: 'search', placeholder: 'filter meshes…' });
  const meshes = h('div', { className: 'meshes' });
  const msg = h('span', { className: 'msg', textContent: 'idle' });
  const gpu = h('span', { className: 'gpu' });
  const bar = h('div', { className: 'bar' });

  const root = h('div', { className: 'kai-hud' + (collapsed ? ' collapsed' : '') },
    h('header', { title: 'Change what Kai is wearing', role: 'button', tabIndex: 0 },
      h('span', { className: 'dot' }), h('span', { className: 'icon', textContent: '👗', ariaHidden: 'true' }),
      h('b', { textContent: 'Wardrobe' }), h('span', { className: 'chev', textContent: '▾' })),
    bar,
    h('div', { className: 'body' },
      charRow,
      modelRow,
      hasSets ? h('div', {}, h('label', { className: 't', textContent: 'Outfit set' }), sets) : null,
      hasSets ? colourRow : null,
      hasSets ? h('div', {}, h('label', { className: 't', textContent: 'In this set' }), parts) : null,
      h('div', {}, h('label', { className: 't', textContent: hasSets ? 'Hair & extras' : 'Accessories' }), layers),
      devMeshes ? h('details', {}, h('summary', { textContent: 'Sub-meshes (raw)' }), h('div', { style: 'margin-top:6px' }, meshFilter), meshes) : null,
    ),
    h('footer', {}, msg, gpu),
  );
  // Docked inside a page region (the home page's stage) rather than floating
  // over the whole window, where it covered the chat when opened.
  if (container !== document.body) root.classList.add('docked');
  container.append(root);

  const header = root.querySelector('header');
  const flip = () => {
    root.classList.toggle('collapsed');
    header.setAttribute('aria-expanded', String(!root.classList.contains('collapsed')));
    try { localStorage.setItem(KEY, root.classList.contains('collapsed') ? '1' : '0'); } catch {}
  };
  header.setAttribute('aria-expanded', String(!collapsed));
  header.addEventListener('click', flip);
  header.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(); }
  });

  const run = (p) => Promise.resolve(p).catch(() => {}); // errors surface via the 'error' event

  charSel.addEventListener('change', () => run(api.loadCharacter(charSel.value)));
  meshFilter.addEventListener('input', renderMeshes);

  function selected() {
    return wardrobe._pending ?? { characterId: wardrobe.characterId, variantId: wardrobe.variantId };
  }

  function renderCharacters() {
    const { characterId } = selected();
    const list = api.listCatalog();
    charSel.replaceChildren(...list.map((c) =>
      h('option', { value: c.id, textContent: c.label, selected: c.id === characterId })));
    charRow.hidden = hasSets && list.length < 2;
  }

  function renderVariants() {
    const { characterId, variantId } = selected();
    const c = api.listCatalog().find((x) => x.id === characterId);
    // With outfit sets, whole-model variants are rare; show the row only if
    // there is actually a choice to make.
    modelRow.hidden = hasSets && (c?.variants ?? []).length < 2;
    variants.replaceChildren(...(c?.variants ?? []).map((v) => {
      const b = h('button', { type: 'button', textContent: v.label });
      b.setAttribute('aria-pressed', String(v.id === variantId));
      b.addEventListener('click', () => run(api.loadCharacter(characterId, v.id)));
      return b;
    }));
  }

  function renderSets() {
    if (!hasSets) return;
    const current = api.getOutfit();
    const list = api.listSets();
    sets.replaceChildren(...list.map((s) => {
      const b = h('button', { type: 'button' }, h('span', { textContent: s.label }),
        s.variants.length > 1 ? h('small', { textContent: `${s.variants.length} colours` }) : null);
      b.setAttribute('aria-pressed', String(s.id === current?.setId));
      b.addEventListener('click', () => {
        root.classList.add('busy');
        msg.textContent = `putting on ${s.label}…`;
        Promise.resolve(api.selectSet(s.id))
          .catch((err) => {
            root.classList.add('err');
            msg.textContent = `couldn't put on ${s.label}: ${err?.message ?? err}`;
            msg.title = msg.textContent;
          })
          .finally(() => root.classList.remove('busy'));
      });
      return b;
    }));
    const active = list.find((s) => s.id === current?.setId);
    colourRow.hidden = !active || active.variants.length < 2;
    colours.replaceChildren(...(active?.variants ?? []).map((v) => {
      const b = h('button', { type: 'button', textContent: v.label });
      b.setAttribute('aria-pressed', String(v.id === current?.variantId));
      b.addEventListener('click', () => run(api.setSetVariant(v.id)));
      return b;
    }));
    const pieces = api.listParts();
    parts.replaceChildren(...(pieces.length ? pieces.map((p) => {
      const cb = h('input', { type: 'checkbox', checked: p.on });
      cb.addEventListener('change', () => { api.togglePart(p.id, cb.checked); renderSets(); });
      return h('label', { className: 'chk' }, cb, h('span', { textContent: p.label }),
        h('small', { textContent: p.group ? 'one of' : '' }));
    }) : [h('div', { className: 'empty', textContent: 'nothing to toggle' })]));
  }

  function renderLayers() {
    const list = hasSets ? api.listExtras() : api.listLayers();
    const rows = list.map((l) => {
      const cb = h('input', { type: 'checkbox', checked: l.on });
      cb.dataset.layer = l.id;
      cb.addEventListener('change', () => api.toggleLayer(l.id, cb.checked));
      return h('label', { className: 'chk' }, cb, h('span', { textContent: l.label }),
        h('small', { textContent: l.group ?? (l.kind === 'prop' ? 'prop' : '') }));
    });
    // Accessories (a hairstyle, earrings): a checkbox to wear, and a colour.
    for (const a of hasSets ? api.listAccessories() : []) {
      const cb = h('input', { type: 'checkbox', checked: a.on });
      const busy = (p) => {
        root.classList.add('busy');
        Promise.resolve(p)
          .catch((err) => { root.classList.add('err'); msg.textContent = String(err?.message ?? err); })
          .finally(() => { root.classList.remove('busy'); renderLayers(); renderMeshes(); });
      };
      cb.addEventListener('change', () => busy(api.toggleAccessory(a.id, cb.checked)));
      const row = [cb, h('span', { textContent: a.label })];
      if (a.variants.length > 1) {
        const sel = h('select', { ariaLabel: `${a.label} colour`, style: 'width:auto;margin-left:auto;padding:1px 4px' },
          ...a.variants.map((v) => h('option', { value: v.id, textContent: v.label, selected: v.id === a.variantId })));
        sel.addEventListener('click', (e) => e.preventDefault()); // keep the label from toggling
        sel.addEventListener('change', () => { cb.checked = true; busy(api.setAccessoryVariant(a.id, sel.value)); });
        row.push(sel);
      }
      rows.push(h('label', { className: 'chk' }, ...row));
    }
    layers.replaceChildren(...(rows.length ? rows : [h('div', { className: 'empty', textContent: 'none defined' })]));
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
    renderCharacters(); renderVariants(); renderSets(); renderLayers(); renderMeshes(); renderGpu();
  }

  if (hasSets) {
    api.onOutfit('setchange', (e) => {
      root.classList.remove('err');
      msg.textContent = `wearing ${e.detail.setId}${e.detail.variantId ? ` · ${e.detail.variantId}` : ''}`;
      renderSets(); renderLayers(); renderMeshes(); renderGpu();
    });
    api.onOutfit('partchange', () => { renderSets(); renderMeshes(); });
    api.onOutfit('catalogchange', () => { renderSets(); renderLayers(); });
    api.onOutfit('extrachange', () => { renderLayers(); renderMeshes(); });
    api.onOutfit('error', (e) => {
      root.classList.add('err');
      msg.textContent = String(e.detail.error?.message ?? e.detail.error);
    });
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
    renderSets(); renderMeshes(); renderGpu();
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
