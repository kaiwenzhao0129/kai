"""Build Kai's outfit sets from the Booth packs, on Venus.

    python3 build_sets.py [set_id ...]        # default: every set below

Reads ~/kai/assets/booth/manuka/extracted (unpack.py + metas.py made it),
converts each costume's FBX to a GLB with Blender (convert_outfit.py), bakes
every colourway's textures, and writes the index the runtime reads:

    ~/kai/avatar/avatars/manuka/sets/index.json
    ~/kai/avatar/avatars/manuka/sets/<set>/outfit.glb, tex/*.webp

A set's *variants* come from the pack's own prefabs - one prefab, one variant,
exactly as the creator shipped them - and its *parts* are the costume's meshes.

Two kinds of prefab are understood:
  full      - the prefab lists every renderer by name, with its materials and
              whether it is on (Manukaji 2, K-Style). Exact.
  override  - the prefab instances the FBX and overrides materials by Unity's
              hashed internal fileID, which names nothing (ANEMONE, Dark Alice).
              The mesh behind each fileID is inferred from which *kinds* of
              material its slots take (see ROLES). Where two meshes take the same
              kinds, the pairing is a guess - TIES lists them so a wrong one is
              a one-line flip.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from unity import alpha_mode, base_color, lil_layers, load_guids, main_texture, read_prefab  # noqa: E402

HOME = Path.home()
EX = HOME / "kai/assets/booth/manuka/extracted"
OUT = HOME / "kai/avatar/avatars/manuka/sets"
BLENDER = HOME / "kai/tools/blender-4.5/blender"
HERE = Path(__file__).parent

# Body areas to pull in under each costume (Manuka_body's Shrink_* keys), so
# skin does not poke through cloth. Chosen per costume by what it covers.
TORSO = {"Shrink_Chest 1": 1, "Shrink_Chest 2": 1, "Shrink_Spine 1": 1, "Shrink_Spine 2": 1}
HIPS = {"Shrink_Hips": 1}

SETS = {
    "manukaji2": {
        "label": "Manukaji 2 · casual",
        "pack": "Manuka Manukaji 2(V1.0)",
        "fbx": "**/FBX/Casual2.fbx",
        "kind": "full",
        "variants": {  # prefab stem -> label
            "Casual2 A": "A", "Casual2 B": "B",
            "Casual2 A2": "A · fuller top", "Casual2 B2": "B · fuller top",
        },
        "groups": {"top": ["Casual2_Tops", "Casual2_Tops_Breastbig"]},
        "labels": {"Casual2_Tops": "Top", "Casual2_Tops_Breastbig": "Top (fuller cut)",
                   "Casual2_Bottoms": "Skirt", "Casual2_Heel": "Heels",
                   "Casual2_Accessories": "Accessories"},
        "shrink": {**TORSO},
    },
    "kstyle": {
        "label": "K-Style uniform",
        "pack": "Manuka K-Style UNIFORM(V1.5)",
        "fbx": "**/_FBX/*.fbx",
        "kind": "full",
        "variants": {"JacketStyle": "Jacket", "CardiganStyle": "Cardigan",
                     "ShirtIN": "Shirt tucked in", "ShirtOUT": "Shirt out"},
        "groups": {"skirt": ["Skirt　pleats", "Skirt　tight"]},
        "labels": {"Skirt　pleats": "Pleated skirt", "Skirt　tight": "Pencil skirt",
                   "NameTag": "Name tag", "rucksack": "Rucksack", "necklace": "Necklace"},
        "shrink": {**TORSO, **HIPS, "Shrink_UpperLeg": 1},
    },
    "darkalice": {
        "label": "Dark Alice",
        "pack": "D.A_manuka",
        "fbx": "**/fbx/DarkAlice_manuka.fbx",
        "kind": "override",
        "prefabs": "**/prefab/manuka/DarkAlice_*.prefab",
        "roles": [  # Unity material name prefix -> the FBX slot it fills
            ("glove_metal", "Metal"), ("Bear", "glove"), ("jelly", "jelly"),
            ("Tshirts", "Dark_Alice"), ("shirts", "Dark_Alice2"), ("legwarmer", "Dark_Alice2"),
            ("stocking", "Stocking"), ("acc", "acc"), ("metal", "Metal"),
            ("lace", "lace"), ("dia", "Dia"),
        ],
        "labels": {"Tshirts": "T-shirt", "Tshirts_armlace": "Arm lace",
                   "Tshirts_ribbon": "T-shirt ribbon", "shirt": "Shirt",
                   "shirts_cross": "Cross", "BearGlove_L": "Bear glove (L)",
                   "BearGlove_R": "Bear glove (R)", "leg_ribbon": "Leg ribbon",
                   "legwarmer": "Leg warmers", "legwarmer_ribbon": "Leg-warmer ribbon",
                   "toy": "Plush toy", "toy_belt": "Toy strap"},
        "shrink": {**TORSO, **HIPS},
    },
    "anemone": {
        "label": "ANEMONE",
        "pack": "ANEMONE_manuka",
        "fbx": "**/fbx/ANEMONE_manuka.fbx",
        "kind": "override",
        "prefabs": "**/ANEMONE/manuka/*.prefab",
        "skip_prefabs": r"^soap bubbles",  # props on another FBX, not the outfit
        "roles": [("shoes", "shoes"), ("camera", "camera"), ("", "cloth")],
        "labels": {"eri": "Collar", "head ribbon": "Head ribbon", "camera": "Camera"},
        "shrink": {**TORSO, **HIPS},
    },
    # Detective Diary is not here: its Manuka pack has meshes and prefabs but no
    # materials or textures - they are in the pack's shared download, which is
    # not among the files in hand (checked 2026-09-27).
}

guids = load_guids(EX)


def pretty(name: str) -> str:
    return re.sub(r"[_\s　]+", " ", name).strip().capitalize()


def mat_info(mat_guid: str) -> tuple[str, dict]:
    """(bake key, {texture, tint}) for a Unity material guid."""
    mat = guids.get(mat_guid)
    if not mat or not mat.exists():
        return "missing-808080", {"texture": None, "tint": [0.5, 0.5, 0.5]}
    tex_guid = main_texture(mat)
    tex = guids.get(tex_guid) if tex_guid else None
    tint = base_color(mat)
    # Opaque in Unity means the texture's alpha is not transparency (lilToon
    # uses it for masks); baked solid, or a cutout would erase whole garments.
    alpha = alpha_mode(mat)
    lil = lil_layers(mat)
    layers = []
    for layer in lil["layers"]:
        path = guids.get(layer["texture"])
        if path and path.exists():
            layers.append({"texture": str(path), "color": layer["color"], "blend": layer["blend"]})
    entry = {"texture": str(tex) if tex and tex.exists() else None, "tint": tint,
             "alpha": alpha, "hsvg": lil["hsvg"], "layers": layers}
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", tex.stem) if tex and tex.exists() else "solid"
    # Named by content, so identical materials in different packs/variants share
    # one file and a changed recipe never reuses a stale one.
    digest = hashlib.sha1(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:10]
    return f"{stem}-{digest}", entry


def fbx_info(fbx: Path) -> dict:
    out = Path("/tmp/kaitts") / f"fbxinfo-{abs(hash(str(fbx)))}.json"
    subprocess.run([str(BLENDER), "-b", "--python", str(HERE / "fbx_slots.py"), "--", str(out), str(fbx)],
                   check=True, capture_output=True)
    return json.loads(out.read_text(encoding="utf-8"))[str(fbx)]


def order_slots(unity_names: list[str], unity_keys: list[str], blender_slots: list) -> list[str]:
    """Unity lists a renderer's materials in its submesh order; Blender's slots
    may differ. Pair them by name where the names say, by position otherwise."""
    if len(blender_slots) <= 1 or len(unity_keys) <= 1:
        return unity_keys[: max(1, len(blender_slots))]
    left = list(range(len(unity_keys)))
    result = []
    for slot in blender_slots:
        s = (slot or "").lower()
        pick = next((i for i in left if s and (s in unity_names[i].lower() or unity_names[i].lower() in s)), None)
        if pick is None:
            pick = left[0]
        left.remove(pick)
        result.append(unity_keys[pick])
        if not left:
            left = list(range(len(unity_keys)))
    return result


def build_full(cfg, pack, meshes_info, bake):
    variants, parts_seen = {}, {}
    for stem, label in cfg["variants"].items():
        prefab = next(pack.glob(f"**/{stem}.prefab"))
        p = read_prefab(prefab)
        textures, parts, shapes = {}, {}, {}
        for r in p.renderers:
            if r.name not in meshes_info:
                continue
            infos = [mat_info(g) for g in r.materials] or [mat_info("")]
            for key, entry in infos:
                bake[key] = entry
            names = [guids[g].stem if g in guids else "" for g in r.materials]
            keys = order_slots(names, [k for k, _ in infos], meshes_info[r.name]["slots"])
            textures[r.name] = [f"tex/{k}.webp" for k in keys]
            parts[r.name] = r.active
            parts_seen.setdefault(r.name, r.active)
            # Every renderer is listed, even with nothing set, so switching
            # variant also releases the previous one's shapes.
            shapes[r.name] = named_shapes(meshes_info[r.name], dict(enumerate(r.shapes)))
        variants[re.sub(r"\W+", "_", stem).strip("_").lower()] = {
            "label": label, "textures": textures, "parts": parts, "shapes": shapes,
        }
    return variants, list(parts_seen)


def named_shapes(mesh_info: dict, weights: dict) -> dict:
    """Unity blend shape weights (index -> 0..100) as {shape key name: 0..1}.

    These are how a pack fits its garments: K-Style sets shape 0 to 100 on
    almost every mesh (its fit to Manuka) and tucks the shirt in or out by
    style. Left at zero, layers clip through each other.
    """
    names = mesh_info.get("shapes", [])
    return {names[i]: round(w / 100.0, 4) for i, w in sorted(weights.items())
            if w > 0 and i < len(names)}


def role_of(mat_name: str, roles) -> str:
    low = mat_name.lower()
    for prefix, role in roles:
        if low.startswith(prefix.lower()):
            return role
    return roles[-1][1]


def build_override(cfg, pack, meshes_info, bake):
    roles = cfg["roles"]
    skip = re.compile(cfg["skip_prefabs"]) if cfg.get("skip_prefabs") else None
    prefabs = sorted(p for p in pack.glob(cfg["prefabs"]) if not (skip and skip.search(p.stem)))
    # Which mesh each hashed fileID is: match the kinds of material an override
    # puts in its slots against the kinds each FBX mesh's slots hold.
    sig = {m: sorted((s or "").lower() for s in d["slots"]) for m, d in meshes_info.items()}
    fid_mesh, taken = {}, set()
    for prefab in prefabs:
        for fid, o in sorted(read_prefab(prefab).overrides.items()):
            mats = [o["materials"][k] for k in sorted(o.get("materials", {}))]
            if not mats or fid in fid_mesh:
                continue
            want = sorted(role_of(guids[g].stem if g in guids else "", roles).lower() for g in mats)
            cands = sorted(m for m, s in sig.items() if s == want and m not in taken)
            if cands:
                fid_mesh[fid] = cands[0]
                taken.add(cands[0])
    variants = {}
    for prefab in prefabs:
        p = read_prefab(prefab)
        textures, shapes = {}, {}
        for fid, o in p.overrides.items():
            mesh = fid_mesh.get(fid)
            if not mesh:
                continue
            if o.get("shapes"):
                shapes[mesh] = named_shapes(meshes_info[mesh], o["shapes"])
            if not o.get("materials"):
                continue
            mats = [o["materials"][k] for k in sorted(o["materials"])]
            infos = [mat_info(g) for g in mats]
            for key, entry in infos:
                bake[key] = entry
            by_role = {role_of(guids[g].stem if g in guids else "", roles).lower(): k
                       for g, (k, _) in zip(mats, infos)}
            slots = meshes_info[mesh]["slots"] or [None]
            textures[mesh] = [f"tex/{by_role.get((s or '').lower(), infos[0][0])}.webp" for s in slots]
        # Meshes a variant does not override take the role's texture from any
        # mesh that shares it (ANEMONE's pattern covers every "cloth" mesh).
        role_tex = {}
        for mesh, files in textures.items():
            for s, f in zip(meshes_info[mesh]["slots"] or [None], files):
                role_tex.setdefault((s or "").lower(), f)
        for mesh, d in meshes_info.items():
            if mesh not in textures:
                slots = d["slots"] or [None]
                if all((s or "").lower() in role_tex for s in slots):
                    textures[mesh] = [role_tex[(s or "").lower()] for s in slots]
        vid = re.sub(r"\W+", "_", prefab.stem).strip("_").lower()
        variants[vid] = {"label": pretty(prefab.stem.replace("DarkAlice_", "No. ")),
                         "textures": textures, "shapes": shapes}
    unresolved = [m for m in meshes_info if m not in fid_mesh.values()]
    return variants, list(meshes_info), fid_mesh, unresolved


def build(set_id: str, cfg: dict) -> dict:
    pack = EX / cfg["pack"]
    fbx = next(pack.glob(cfg["fbx"]))
    meshes_info = fbx_info(fbx)
    bake: dict = {}
    notes = []
    if cfg["kind"] == "full":
        variants, meshes = build_full(cfg, pack, meshes_info, bake)
    else:
        variants, meshes, fid_mesh, unresolved = build_override(cfg, pack, meshes_info, bake)
        if unresolved:
            notes.append(f"no override matched: {unresolved}")
    default_vid = next(iter(variants))
    default = variants[default_vid]["textures"]
    spec_meshes = {}
    for m in meshes:
        files = default.get(m)
        if not files:  # never textured by any variant: take the first that has it
            files = next((v["textures"][m] for v in variants.values() if m in v["textures"]), None)
        if not files:
            bake.setdefault("solid-bfbfbf", {"texture": None, "tint": [0.75, 0.75, 0.75]})
            files = ["tex/solid-bfbfbf.webp"]
        spec_meshes[m] = [Path(f).stem for f in files]
    out = OUT / set_id
    spec = {"fbx": str(fbx), "out_glb": str(out / "outfit.glb"), "tex_dir": str(out / "tex"),
            "max_tex": 1024, "bake": bake, "meshes": spec_meshes}
    spec_path = Path("/tmp/kaitts") / f"spec-{set_id}.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    run = subprocess.run([str(BLENDER), "-b", "--python", str(HERE / "convert_outfit.py"), "--", str(spec_path)],
                         capture_output=True, text=True)
    result = next((line for line in run.stdout.splitlines() if line.startswith("RESULT ")), None)
    if not result:
        raise RuntimeError(f"{set_id}: conversion failed\n{run.stdout[-2000:]}\n{run.stderr[-2000:]}")

    groups = {m: g for g, ms in cfg.get("groups", {}).items() for m in ms}
    labels = cfg.get("labels", {})
    first_parts = variants[default_vid].get("parts", {})
    parts = {}
    for m in meshes:
        part = {"label": labels.get(m, pretty(m)), "meshes": [m]}
        if m in groups:
            part["group"] = groups[m]
        if first_parts.get(m) is False:
            part["default"] = False
        parts[m] = part
    for v in variants.values():
        v.pop("_keys", None)
    # `version` busts the week-long cache the model mount sets: a rebuilt set
    # keeps its file names, and without this browsers would keep the old one.
    entry = {"label": cfg["label"], "file": "outfit.glb", "version": int(time.time()),
             "defaultVariant": default_vid,
             "shrink": cfg.get("shrink", {}), "parts": parts, "variants": variants}
    print(f"{set_id}: {len(variants)} variants, {len(parts)} parts, {len(bake)} textures, "
          f"{json.loads(result[7:])['size'] // 1024} KB" + (f"  NOTE {notes}" if notes else ""))
    return entry


def main(argv):
    wanted = argv or list(SETS)
    index_path = OUT / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {"sets": {}}
    for set_id in wanted:
        index["sets"][set_id] = build(set_id, SETS[set_id])
    OUT.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print("index:", index_path, sorted(index["sets"]))


if __name__ == "__main__":
    main(sys.argv[1:])
