// kai-catalog.js — Kai's avatar catalog (Module 35 wardrobe).
//
// Schema: see wardrobe/catalog.js. Paths are relative to index.html.
// Only list files that exist — a variant whose .vrm is missing shows an error in
// the HUD and Kai stays in her current outfit.
//
// One body, many costumes. MANUKA.vrm is the body and her café uniform; every
// other costume is an *outfit set* (wardrobe/outfits.js): a GLB converted from
// a Booth pack and worn over the same body. The sets are listed in
// avatars/manuka/sets/index.json, which tools/wardrobe/build_sets.py writes on
// Venus from ~/kai/assets/booth/manuka — so adding a costume is a converter
// run, not a code change.

export const KAI_CATALOG = {
  basePath: "/avatar/",
  defaultCharacter: "manuka",

  characters: {
    manuka: {
      label: "Manuka",
      defaultVariant: "default",
      // Layers = named sub-meshes inside MANUKA.vrm (ver1.02). No `default` given, so
      // each starts as the model file ships it; the HUD / orchestrator toggles from there.
      layers: {
        apron: { label: "Apron", meshes: ["Manuka_costume_apron"] },
        nameplate: { label: "Nameplate", meshes: ["Manuka_costume_apron_nameplate"] },
        shirt: { label: "Shirt", meshes: ["Manuka_costume_shirt"] },
        tie: { label: "Tie", meshes: ["Manuka_costume_tie"] },
        shorts: { label: "Shorts", meshes: ["Manuka_costume_shorts"] },
        shoes: { label: "Shoes", meshes: ["Manuka_costume_shoes"] },
        bracelet: { label: "Bracelet", meshes: ["Manuka_costume_bracelet"] },
        stockings: { label: "Stockings", meshes: ["Manuka_underwear_stocking"] },
        bun: { label: "Hair bun", meshes: ["Manuka_hair_bun"] },
        twin: { label: "Twin tails", meshes: ["Manuka_hair_twin"] },
        ribbon: { label: "Hair ribbon", meshes: ["Manuka_hair_ribbon"] },
        hairpin: { label: "Hairpin", meshes: ["Manuka_hairpin"] },
        ears: { label: "Kemono ears", meshes: ["Manuka_kemono_ear"] },
        tail: { label: "Tail", meshes: ["Manuka_kemono_tail"] },
      },
      // Outfit sets. `builtin` is the uniform inside MANUKA.vrm: its pieces are
      // the layers named here, and choosing any other set hides them. Every
      // layer NOT named here (hair, ears, tail) is "Hair & extras" - worn with
      // whichever set is on.
      sets: {
        index: "avatars/manuka/sets/index.json",
        builtin: {
          label: "Café uniform",
          parts: ["apron", "nameplate", "shirt", "tie", "shorts", "shoes", "bracelet", "stockings"],
        },
      },
      variants: {
        default: { label: "Default", file: "avatars/manuka/MANUKA.vrm" },
      },
    },
  },
};
