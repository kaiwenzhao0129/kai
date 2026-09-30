// Persona packages in the wardrobe: a card per character, and the body that
// follows whoever is speaking.
//
// A package (kai/personas) may bring its own avatar.vrm. It is registered into
// the wardrobe catalog as one more character ("persona:<id>") and loaded through
// the same Wardrobe.loadCharacter the outfit HUD uses, so disposal, the fade and
// the expression re-binding are the ones that already work. A package with no
// avatar keeps whatever body is on screen. Outfit sets belong to Manuka's body;
// while a persona's own body is on, that section is hidden rather than offered
// for a skeleton it was never fitted to.
//
// Two ways a switch reaches this page, and both end in follow():
//   - a card here: PUT /personas/{id}/activate, then follow(), then onSwap
//     (the page adopts the new conversation and speaks the greeting);
//   - anywhere else (a voice command, another tab): the backend changes the
//     device state's `persona`, the feed fires `kai-persona`, and follow() runs.

const PREFIX = "persona:";

const STYLES = `
.kai-hud .personas{display:grid;grid-template-columns:repeat(auto-fill,minmax(64px,1fr));gap:6px}
.kai-hud .personas button{display:flex;flex-direction:column;align-items:center;gap:3px;padding:5px 4px;cursor:pointer;
  background:rgba(255,255,255,.04);color:inherit;border:1px solid rgba(255,255,255,.08);border-radius:8px;font:inherit}
.kai-hud .personas button:hover{background:rgba(255,255,255,.1)}
.kai-hud .personas button[aria-pressed=true]{background:#7c5cff;border-color:#9c84ff;color:#fff}
.kai-hud .personas .face{width:44px;height:44px;border-radius:50%;object-fit:cover;background:rgba(255,255,255,.1);
  display:grid;place-items:center;font-size:18px;font-weight:600}
.kai-hud .personas span{font-size:10.5px;line-height:1.2;text-align:center;overflow-wrap:anywhere}
.kai-hud select.relationship{width:100%;padding:5px 6px;border-radius:8px;font:inherit;color:inherit;
  background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12)}
.kai-hud select.relationship option{color:#111}
`;

const h = (tag, props = {}, ...kids) => {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...kids.filter((k) => k != null));
  return el;
};

export function createPersonas({ avatar, catalog, onSwap = () => {} }) {
  let list = [];
  let active = "kai";
  let shown = null; // the persona whose body is on screen
  let grid = null;
  const defaultCharacter = catalog.defaultCharacter;

  async function refresh() {
    try {
      const res = await fetch("/personas");
      if (!res.ok) return;
      const body = await res.json();
      list = body.personas || [];
      active = body.active || "kai";
      render();
    } catch (e) {
      console.warn("[personas] cannot list", e);
    }
  }

  function render() {
    if (!grid) return;
    grid.replaceChildren(
      ...list.map((p) => {
        const face = p.preview_url
          ? h("img", { className: "face", src: p.preview_url, alt: "" })
          : h("div", { className: "face", textContent: (p.display_name || p.id).slice(0, 1) });
        const card = h("button", { title: p.description || p.display_name, type: "button" },
          face, h("span", { textContent: p.display_name }));
        card.setAttribute("aria-pressed", String(p.id === active));
        card.addEventListener("click", () => activate(p.id));
        return card;
      }),
    );
  }

  // The body for `personaId`. Idempotent, so a card click and the feed frame it
  // causes do not load the model twice.
  async function follow(personaId) {
    if (personaId === shown) return;
    active = personaId;
    render();
    let persona = list.find((p) => p.id === personaId);
    if (!persona && personaId !== "kai") {
      await refresh();
      persona = list.find((p) => p.id === personaId);
    }
    const url = persona?.avatar_url;
    try {
      if (url) {
        const character = PREFIX + personaId;
        avatar.wardrobe.registerPack({
          characters: {
            [character]: {
              label: persona.display_name,
              variants: { default: { label: "Default", file: new URL(url, location.href).href } },
            },
          },
        });
        await avatar.load(character, "default");
      } else if (String(avatar.wardrobe?.characterId || "").startsWith(PREFIX)) {
        // Leaving a persona that had its own body: back to Kai's.
        await avatar.load(defaultCharacter);
      }
      shown = personaId;
      setOutfitsVisible(!url);
      // For the page: whose name goes under the face.
      window.dispatchEvent(
        new CustomEvent("kai-persona-shown", {
          detail: { id: personaId, display_name: persona?.display_name || null },
        }),
      );
    } catch (e) {
      console.error("[personas] could not load the body for", personaId, e);
    }
  }

  async function activate(personaId) {
    const res = await fetch(`/personas/${encodeURIComponent(personaId)}/activate`, { method: "PUT" });
    if (!res.ok) {
      console.warn("[personas] activate failed", res.status);
      return null;
    }
    const swap = await res.json();
    await follow(swap.persona_id);
    onSwap(swap);
    return swap;
  }

  function setOutfitsVisible(visible) {
    // Outfit sets are fitted to Manuka's body - hide them on anyone else's.
    const hud = grid?.closest(".kai-hud");
    if (!hud) return;
    for (const label of hud.querySelectorAll(".body > div > label.t")) {
      const text = label.textContent;
      if (["Outfit set", "Colour", "In this set", "Hair & extras"].includes(text)) {
        label.parentElement.hidden = !visible;
      }
    }
  }

  // The device state's `persona`, from the feed: a switch made anywhere else.
  window.addEventListener("kai-persona", (e) => follow(e.detail));

  return {
    refresh,
    follow,
    activate,
    get active() {
      return active;
    },
    // Put the cards at the top of the wardrobe HUD's body.
    mount(hud) {
      if (!document.getElementById("kai-personas-css")) {
        document.head.append(h("style", { id: "kai-personas-css", textContent: STYLES }));
      }
      const body = hud?.querySelector(".body");
      if (!body) return;
      grid = h("div", { className: "personas", role: "group" });
      // Who she is to you: one sentence of her prompt, swapped. Her voice,
      // character and memories are other things and stay as they are.
      const relationship = h("select", { className: "relationship", id: "kai-relationship" });
      relationship.setAttribute("aria-label", "Relationship");
      const showRelationship = (state) => {
        const options = state.options.map((o) => h("option", { value: o.id, textContent: o.label }));
        if (state.active === "custom") {
          options.unshift(h("option", { value: "custom", textContent: "Custom", disabled: true }));
        }
        relationship.replaceChildren(...options);
        relationship.value = state.active;
      };
      relationship.addEventListener("change", async () => {
        const res = await fetch(`/personality/relationships/${encodeURIComponent(relationship.value)}`,
          { method: "PUT" });
        if (res.ok) showRelationship(await res.json());
        else console.warn("[relationship] could not change", res.status);
      });
      fetch("/personality/relationships")
        .then((res) => (res.ok ? res.json() : null))
        .then((state) => state && showRelationship(state))
        .catch((e) => console.warn("[relationship] cannot list", e));
      body.prepend(h("div", {}, h("label", { className: "t", textContent: "Relationship" }), relationship));
      body.prepend(h("div", {}, h("label", { className: "t", textContent: "Persona" }), grid));
      refresh().then(() => follow(active));
    },
  };
}
