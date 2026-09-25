// Module 35 · Companion — Avatar catalog & resource packs.
//
// ─── Schema ──────────────────────────────────────────────────────────────────
// characters.<characterId> = {
//   label:          display name
//   defaultVariant: variantId used when loadCharacter() gets no variant
//   transform?:     { position:[x,y,z], rotationY:deg, scale:n }  per-rig offset
//   moods?:         { <mood>: { <expressionName>: weight } }       overrides DEFAULT_MOODS
//   layers?:        { <layerId>: LayerDef }   shared by every variant
//   variants: {
//     <variantId>: {
//       label: display name
//       file:  path/URL to a .vrm (relative paths resolve against the pack's basePath)
//       layers?:  { <layerId>: LayerDef | null }  add/override (null = remove) character layers
//       defaults?: { <layerId>: boolean }         initial on/off for this outfit
//     }
//   }
// }
//
// LayerDef (one of `meshes` or `prop`):
//   label:     display name
//   meshes?:   ['NodeName', /regex/]  sub-meshes inside the VRM (Booth multi-layer avatars)
//   prop?:     { url, bone:'head', position:[x,y,z], rotation:[deg,deg,deg], scale:n|[x,y,z] }
//              external glTF/GLB parented to a VRM humanoid bone
//   default?:  boolean (default true)
//   group?:    exclusive group id — enabling one layer disables the rest (e.g. hairstyles)
//   shapeKeys?:{ 'MeshName': { 'ShapeKey': weight } } applied while the layer is ON
//              (e.g. shrink the body under a jacket to stop clipping)
//
// To add a pack: add an entry below, or drop a pack.json next to your models and
// call  KaiWardrobe.loadPack('./avatars/manuka/pack.json').

const SAMPLE_VRM =
  'https://cdn.jsdelivr.net/gh/pixiv/three-vrm@dev/packages/three-vrm/examples/models/VRM1_Constraint_Twist_Sample.vrm';
const DUCK_GLB =
  'https://cdn.jsdelivr.net/gh/KhronosGroup/glTF-Sample-Models@master/2.0/Duck/glTF-Binary/Duck.glb';

/** Kai mood → VRM expression weights. Preset names are VRM 1.0 (three-vrm maps VRM0 automatically). */
export const DEFAULT_MOODS = {
  neutral: {},
  happy: { happy: 0.8 },
  amused: { happy: 0.55, relaxed: 0.25 },
  teasing: { relaxed: 0.55, happy: 0.25, blinkRight: 0.35 }, // half-wink smirk
  sad: { sad: 0.7 },
  angry: { angry: 0.65 },
  surprised: { surprised: 0.8 },
  sleepy: { relaxed: 0.6, blink: 0.45 },
};

export const AVATAR_CATALOG = {
  basePath: './avatars/',
  defaultCharacter: 'sample',

  characters: {
    // Works out of the box (pulls the three-vrm sample over the CDN) so the
    // swap/dispose pipeline can be exercised before your own files are in place.
    sample: {
      label: 'Sample (CDN)',
      defaultVariant: 'default',
      layers: {
        duck: {
          label: 'Duck hat (prop)',
          prop: { url: DUCK_GLB, bone: 'head', position: [0, 0.2, 0], rotation: [0, 90, 0], scale: 0.1 },
          default: false,
        },
      },
      variants: {
        default: { label: 'Default', file: SAMPLE_VRM },
        shifted: {
          label: 'Reload test',
          file: SAMPLE_VRM,
          defaults: { duck: true },
        },
      },
    },

    shinra: {
      label: 'Shinra',
      defaultVariant: 'gothic',
      moods: {
        // Booth models often ship custom expressions; map Kai moods onto them.
        teasing: { Smug: 0.8 },
      },
      layers: {
        glasses: { label: 'Glasses', meshes: ['Glasses', /^Megane/i], default: false },
        choker: { label: 'Choker', meshes: ['Choker'] },
        hairLong: { label: 'Long hair', meshes: ['Hair_Long'], group: 'hair' },
        hairTwin: { label: 'Twin tails', meshes: ['Hair_Twin'], group: 'hair', default: false },
      },
      variants: {
        gothic: {
          label: 'Gothic Dress',
          file: 'shinra/shinra_gothic.vrm',
          layers: {
            jacket: {
              label: 'Bolero',
              meshes: ['Bolero'],
              shapeKeys: { Body: { Shrink_Arms: 1 } },
            },
          },
        },
        school: { label: 'School Uniform', file: 'shinra/shinra_school.vrm', defaults: { glasses: true } },
        street: {
          label: 'Streetwear',
          file: 'shinra/shinra_street.vrm',
          layers: {
            choker: null, // this outfit has no choker mesh
            hoodie: { label: 'Hoodie', meshes: ['Hoodie'] },
          },
        },
      },
    },

    manuka: {
      label: 'Manuka',
      defaultVariant: 'school',
      layers: {
        ribbon: { label: 'Hair ribbon', meshes: ['Ribbon'] },
        jacket: { label: 'Jacket', meshes: ['Jacket', 'Jacket_Inner'] },
      },
      variants: {
        school: { label: 'School Uniform', file: 'manuka/manuka_school.vrm' },
        street: { label: 'Streetwear', file: 'manuka/manuka_street.vrm', defaults: { jacket: false } },
      },
    },
  },
};

// ─── Pack registration ───────────────────────────────────────────────────────

function isAbsoluteURL(p) {
  return /^([a-z]+:)?\/\//i.test(p) || p.startsWith('/') || p.startsWith('data:') || p.startsWith('blob:');
}

function resolvePath(p, base) {
  if (!p || isAbsoluteURL(p) || !base) return p;
  return new URL(p, new URL(base, location.href)).href;
}

function resolveLayers(layers, base) {
  if (!layers) return layers;
  for (const def of Object.values(layers)) {
    if (def?.prop?.url) def.prop.url = resolvePath(def.prop.url, base);
  }
  return layers;
}

/**
 * Merge a resource pack into a catalog. Existing characters are extended
 * (new variants/layers added, same ids overwritten), new ones are created.
 * Relative paths are resolved against `pack.basePath` (or `baseURL`).
 */
export function registerPack(catalog, pack, baseURL = pack.basePath ?? catalog.basePath) {
  for (const [charId, incoming] of Object.entries(pack.characters ?? {})) {
    const target = (catalog.characters[charId] ??= { label: charId, variants: {}, layers: {} });
    const { variants = {}, layers, moods, ...rest } = incoming;
    Object.assign(target, rest);
    if (moods) target.moods = { ...target.moods, ...moods };
    if (layers) target.layers = { ...target.layers, ...resolveLayers(structuredCloneSafe(layers), baseURL) };

    target.variants ??= {};
    for (const [varId, v] of Object.entries(variants)) {
      const variant = structuredCloneSafe(v);
      variant.file = resolvePath(variant.file, baseURL);
      resolveLayers(variant.layers, baseURL);
      target.variants[varId] = variant;
    }
    target.defaultVariant ??= Object.keys(target.variants)[0];
  }
  return catalog;
}

/** Fetch a pack.json and register it; paths inside resolve relative to the JSON's URL. */
export async function loadPack(catalog, url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Pack ${url}: HTTP ${res.status}`);
  const pack = await res.json();
  const base = pack.basePath ? resolvePath(pack.basePath, url) : new URL('.', new URL(url, location.href)).href;
  return registerPack(catalog, pack, base);
}

/** Normalise the built-in catalog once (resolve basePath-relative files). */
export function prepareCatalog(catalog) {
  const base = catalog.basePath;
  for (const c of Object.values(catalog.characters)) {
    resolveLayers(c.layers, base);
    for (const v of Object.values(c.variants)) {
      v.file = resolvePath(v.file, base);
      resolveLayers(v.layers, base);
    }
    c.defaultVariant ??= Object.keys(c.variants)[0];
  }
  return catalog;
}

/** Effective layer table for character+variant (character layers ⊕ variant overrides). */
export function resolveLayerDefs(catalog, characterId, variantId) {
  const c = catalog.characters[characterId];
  const v = c?.variants[variantId];
  const merged = { ...(c?.layers ?? {}) };
  for (const [id, def] of Object.entries(v?.layers ?? {})) {
    if (def === null) delete merged[id];
    else merged[id] = def;
  }
  return merged;
}

// RegExp survives structuredClone, but functions would not; keep a fallback anyway.
function structuredCloneSafe(obj) {
  try { return structuredClone(obj); } catch { return { ...obj }; }
}
