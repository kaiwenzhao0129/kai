// presets.js - a saved look for each outfit set.
//
// Take the hair bun off under SWAN, press "Save look", and SWAN comes back that
// way next time it is chosen - here, on the device, anywhere that opens the
// page, because presets are kept by the backend (`/wardrobe/presets`).
//
// A look is made of FIELDS, and adding one later is one call:
//
//   registerField("glasses", {
//     capture: () => ({ on: glasses.on }),       // what to save for this set
//     apply: async (saved) => glasses.set(saved), // put it back
//   });
//
// Fields apply in registration order. A preset saved before a field existed
// simply has no value for it, and that field is left as it is.

const FIELDS = new Map();

/** Add something a look is made of. See the header. */
export function registerField(name, { capture, apply }) {
  FIELDS.set(name, { capture, apply });
}

const STYLES = `
.kai-hud .presets{display:flex;gap:6px;align-items:center}
.kai-hud .presets button{padding:5px 8px;cursor:pointer;font:inherit;font-size:11px;color:inherit;
  background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:8px}
.kai-hud .presets button:hover{background:rgba(255,255,255,.1)}
.kai-hud .presets button.save{background:#7c5cff;border-color:#9c84ff;color:#fff}
.kai-hud .presets small{opacity:.6;font-size:10.5px;margin-left:auto}
`;

export function createPresets({ api, outfits, fetchImpl = (...a) => fetch(...a) }) {
  let all = {};
  let lastSet = null;
  let applying = false;
  let pendingApply = null;
  let status = null;

  // -- the built-in fields ------------------------------------------------------
  // The set itself is not a field: a preset belongs to one set.
  registerField("variant", {
    capture: () => outfits.variantId,
    apply: async (v) => {
      if (v && v !== outfits.variantId && outfits.sets[outfits.setId]?.variants?.[v]) {
        await outfits.setVariant(v);
      }
    },
  });
  registerField("parts", {
    capture: () => ({ ...outfits.partOn }),
    apply: async (parts) => {
      for (const [id, on] of Object.entries(parts ?? {})) {
        if (outfits.sets[outfits.setId]?.parts?.[id]) outfits.togglePart(id, on);
      }
    },
  });
  // Her own hair and ears (the hair bun, twin tails, kemono ears, tail).
  registerField("body", {
    capture: () => Object.fromEntries((api.listExtras?.() ?? []).map((l) => [l.id, l.on])),
    apply: async (body) => {
      for (const [id, on] of Object.entries(body ?? {})) api.toggleLayer(id, on);
    },
  });
  // Accessories worn over the set, each in its colour.
  registerField("accessories", {
    capture: () => ({ ...(outfits.getState().extras ?? {}) }),
    apply: async (worn) => {
      const want = worn ?? {};
      for (const id of Object.keys(outfits.getState().extras ?? {})) {
        if (!(id in want)) outfits.takeOffExtra(id);
      }
      for (const [id, variant] of Object.entries(want)) {
        if (outfits.extras[id]) await outfits.wearExtra(id, variant).catch(() => {});
      }
    },
  });

  // -- storage ------------------------------------------------------------------
  async function load() {
    const initialSet = outfits.setId;
    const initialLook = JSON.stringify(capture());
    try {
      const res = await fetchImpl("/wardrobe/presets", { credentials: "same-origin" });
      if (res.ok) {
        all = await res.json();
        // The initial set does not emit setchange. Restore its saved look on
        // refresh, but never overwrite a choice made while the request ran.
        if (all[initialSet] && outfits.setId === initialSet
            && JSON.stringify(capture()) === initialLook) {
          await apply(all[initialSet]);
        }
      }
    } catch (e) {
      console.warn("[presets] cannot read saved looks", e);
    }
  }

  function capture() {
    const preset = { version: 1 };
    for (const [name, f] of FIELDS) {
      try {
        preset[name] = f.capture();
      } catch (e) {
        console.warn(`[presets] ${name} could not be captured`, e);
      }
    }
    return preset;
  }

  async function apply(preset, setId = outfits.setId) {
    if (applying) {
      pendingApply = { preset, setId };
      return;
    }
    applying = true;
    try {
      for (const [name, f] of FIELDS) {
        // A texture or accessory load can finish after another set was chosen.
        // Do not apply the remaining pieces of the old look to the new set.
        if (outfits.setId !== setId) break;
        if (!(name in preset)) continue;
        try {
          await f.apply(preset[name]);
        } catch (e) {
          console.warn(`[presets] ${name} could not be applied`, e);
        }
      }
    } finally {
      applying = false;
      const pending = pendingApply;
      pendingApply = null;
      if (pending && outfits.setId === pending.setId) {
        await apply(pending.preset, pending.setId);
      }
    }
  }

  async function save(setId = outfits.setId) {
    const preset = capture();
    const res = await fetchImpl(`/wardrobe/presets/${encodeURIComponent(setId)}`, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(preset),
    });
    if (!res.ok) throw new Error(`save failed (${res.status})`);
    all[setId] = preset;
    renderStatus();
    return preset;
  }

  async function reset(setId = outfits.setId) {
    await fetchImpl(`/wardrobe/presets/${encodeURIComponent(setId)}`, {
      method: "DELETE",
      credentials: "same-origin",
    });
    delete all[setId];
    renderStatus();
  }

  // Choosing a set puts its saved look on. A variant change within the set does
  // not: that is someone adjusting the look, not choosing it.
  outfits.addEventListener("setchange", (e) => {
    const id = e.detail?.setId;
    if (id === lastSet) return;
    lastSet = id;
    renderStatus();
    if (all[id]) apply(all[id], id);
  });

  function renderStatus() {
    if (status) status.textContent = all[outfits.setId] ? "saved look" : "no saved look";
  }

  const ready = load();

  return {
    ready,
    save,
    reset,
    capture,
    apply,
    get: (setId = outfits.setId) => all[setId] ?? null,
    registerField,
    // "Save look" / "Reset" under the set's pieces in the wardrobe panel.
    mount(hud) {
      const body = hud?.querySelector(".body");
      if (!body) return;
      if (!document.getElementById("kai-presets-css")) {
        const style = document.createElement("style");
        style.id = "kai-presets-css";
        style.textContent = STYLES;
        document.head.append(style);
      }
      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "save";
      saveBtn.textContent = "Save look";
      saveBtn.title = "Wear this set this way every time it is chosen";
      const resetBtn = document.createElement("button");
      resetBtn.type = "button";
      resetBtn.textContent = "Reset";
      resetBtn.title = "Forget the saved look for this set";
      status = document.createElement("small");
      const row = document.createElement("div");
      row.className = "presets";
      row.append(saveBtn, resetBtn, status);
      const wrap = document.createElement("div");
      const label = document.createElement("label");
      label.className = "t";
      label.textContent = "Look for this set";
      wrap.append(label, row);
      saveBtn.addEventListener("click", () =>
        save().then(
          () => (status.textContent = "saved ✓"),
          (e) => (status.textContent = String(e.message ?? e)),
        ),
      );
      resetBtn.addEventListener("click", () => reset());
      // After "In this set" - the pieces this look is mostly about.
      const pieces = [...body.children].find((c) => c.querySelector?.("label.t")?.textContent === "In this set");
      if (pieces) pieces.after(wrap);
      else body.append(wrap);
      ready.then(renderStatus);
    },
  };
}
