// kai-catalog.js — Kai's avatar catalog (Module 35 wardrobe).
//
// Schema: see wardrobe/catalog.js. Paths are relative to index.html.
// Only list files that exist — a variant whose .vrm is missing shows an error in
// the HUD and Kai stays in her current outfit.
//
// Source packages (Booth .unitypackage, not web-loadable) live OUTSIDE the served
// folder, in ~/kai/assets/booth/manuka/. Build a VRM from them in Unity, export
// VRM 0.x into avatars/manuka/, then add a variant line below.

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
      variants: {
        default: { label: "Default", file: "avatars/manuka/MANUKA.vrm" },

        // After exporting from Unity (packages in ~/kai/assets/booth/manuka/zips):
        // detective: { label: "Detective", file: "avatars/manuka/manuka_detective.vrm" },
        // kstyle:    { label: "K-Style Uniform", file: "avatars/manuka/manuka_kstyle.vrm" },
        // anemone:   { label: "Anemone", file: "avatars/manuka/manuka_anemone.vrm" },
        // da:        { label: "D.A", file: "avatars/manuka/manuka_da.vrm" },
        // casual2:   { label: "Manukaji 2", file: "avatars/manuka/manuka_casual2.vrm" },
        // Outfits that keep the base hair/ears can share the layers above; outfit-only
        // parts go in that variant's own `layers: {...}`.
      },
    },

    shinra: {
      label: "Shinra",
      defaultVariant: "default",
      variants: {
        default: { label: "Default", file: "avatars/shinra/Shinra.vrm" }, // the original CONFIG.modelUrl
      },
    },
  },
};
