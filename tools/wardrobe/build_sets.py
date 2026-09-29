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
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from unity import (  # noqa: E402
    alpha_mask,
    alpha_mode,
    base_color,
    lil_layers,
    load_guids,
    main_texture,
    read_prefab,
    sheen,
)

HOME = Path.home()
EX = HOME / "kai/assets/booth/manuka/extracted"
OUT = HOME / "kai/avatar/avatars/manuka/sets"
BLENDER = HOME / "kai/tools/blender-4.5/blender"
HERE = Path(__file__).parent

# Body areas to pull in under each costume (Manuka_body's Shrink_* keys), so
# skin does not poke through cloth. Chosen per costume by what it covers.
TORSO = {
    "Shrink_Chest 1": 1,
    "Shrink_Chest 2": 1,
    "Shrink_Spine 1": 1,
    "Shrink_Spine 2": 1,
}
HIPS = {"Shrink_Hips": 1}
CHEST = {"Shrink_Chest 1": 1, "Shrink_Chest 2": 1}
SPINE = {"Shrink_Spine 1": 1, "Shrink_Spine 2": 1}
THIGHS = {"Shrink_UpperLeg": 1}

SETS = {
    "manukaji2": {
        "label": "Manukaji 2 · casual",
        "pack": "Manuka Manukaji 2(V1.0)",
        "fbx": "**/FBX/Casual2.fbx",
        "kind": "full",
        "variants": {  # prefab stem -> label
            "Casual2 A": "A",
            "Casual2 B": "B",
            "Casual2 A2": "A · fuller top",
            "Casual2 B2": "B · fuller top",
        },
        "groups": {"top": ["Casual2_Tops", "Casual2_Tops_Breastbig"]},
        "labels": {
            "Casual2_Tops": "Top",
            "Casual2_Tops_Breastbig": "Top (fuller cut)",
            "Casual2_Bottoms": "Skirt",
            "Casual2_Heel": "Heels",
            "Casual2_Accessories": "Accessories",
        },
        "shrink": {},
        # Off the shoulder: only the waist is under cloth.
        "covers": {
            "Casual2_Tops": SPINE,
            "Casual2_Tops_Breastbig": SPINE,
            "Casual2_Bottoms": HIPS,
        },
    },
    "kstyle": {
        "label": "K-Style uniform",
        "pack": "Manuka K-Style UNIFORM(V1.5)",
        "fbx": "**/_FBX/*.fbx",
        "kind": "full",
        "variants": {
            "JacketStyle": "Jacket",
            "CardiganStyle": "Cardigan",
            "ShirtIN": "Shirt tucked in",
            "ShirtOUT": "Shirt out",
        },
        "groups": {"skirt": ["Skirt　pleats", "Skirt　tight"]},
        "labels": {
            "Skirt　pleats": "Pleated skirt",
            "Skirt　tight": "Pencil skirt",
            "NameTag": "Name tag",
            "rucksack": "Rucksack",
            "necklace": "Necklace",
        },
        "shrink": {**TORSO, **HIPS, "Shrink_UpperLeg": 1},
    },
    "darkalice": {
        "label": "Dark Alice",
        "pack": "D.A_manuka",
        "fbx": "**/fbx/DarkAlice_manuka.fbx",
        "kind": "override",
        "prefabs": "**/prefab/manuka/DarkAlice_*.prefab",
        "roles": [  # Unity material name prefix -> the FBX slot it fills
            ("glove_metal", "Metal"),
            ("Bear", "glove"),
            ("jelly", "jelly"),
            ("Tshirts", "Dark_Alice"),
            ("shirts", "Dark_Alice2"),
            ("legwarmer", "Dark_Alice2"),
            ("stocking", "Stocking"),
            ("acc", "acc"),
            ("metal", "Metal"),
            ("lace", "lace"),
            ("dia", "Dia"),
        ],
        "labels": {
            "Tshirts": "T-shirt",
            "Tshirts_armlace": "Arm lace",
            "Tshirts_ribbon": "T-shirt ribbon",
            "shirt": "Shirt",
            "shirts_cross": "Cross",
            "BearGlove_L": "Bear glove (L)",
            "BearGlove_R": "Bear glove (R)",
            "leg_ribbon": "Leg ribbon",
            "legwarmer": "Leg warmers",
            "legwarmer_ribbon": "Leg-warmer ribbon",
            "toy": "Plush toy",
            "toy_belt": "Toy strap",
        },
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
    # -- batch 2, 2026-09-28 -------------------------------------------------
    "punkcorset": {
        "label": "Punk corset",
        "pack": "3BON Punk_corset_Manuka__3BON_",
        "fbx": "**/FBX/*.fbx",
        "kind": "full",
        "variants": {
            "Punk corset Manuka": "Style 1",
            "Punk corset Manuka 2": "Style 2",
        },
        "labels": {"Neckless": "Necklace"},
        "shrink": {},
        "covers": {"shirts": TORSO, "corset": SPINE, "Skirt": HIPS},
    },
    "alluring": {
        "label": "Alluring",
        "pack": "Alluring",
        "fbx": "**/Alluring_C09/Manuka/FBX/*.fbx",
        "kind": "full",
        # Prefab/ and Prefab/MA/ are the same colourways; MA is for Modular
        # Avatar, which is Unity plumbing and means nothing here.
        "variant_glob": "**/Alluring_C09/Manuka/Prefab/*.prefab",
        "variant_strip": r"_C09_Alluring\(Manuka\)",
        "groups": {"corset": ["Corset(Small)", "Corset(Big~Plus)"]},
        "labels": {
            "Corset(Small)": "Corset",
            "Corset(Big~Plus)": "Corset (fuller cut)",
        },
        "shrink": {},
    },
    "itazura": {
        "label": "Itazura Devil",
        "pack": "Irazura Devil Fullset",
        "fbx": "**/for MANUKA/_FBX/MANUKA_ItazuraDevil.fbx",
        "kind": "full",
        "variant_glob": "**/for MANUKA/ItazuraDevil/*.prefab",
        "labels": {"TOP": "Top", "Tights.2": "Tights (2)", "Garter.2": "Garter (2)"},
        # "purple4" and "red" are dark cloth with a coloured reflection; the
        # web has no reflections, so bake it in or both read as black.
        "sheen": 0.6,
        # White cloth on a white texture, lit past what lilToon's shadow colour
        # would allow in Unity: its folds vanished. A step down, this one only.
        "tone": {"white": 0.85},
        "shrink": {},
        "covers": {"TOP": SPINE, "Skirt": HIPS},
    },
    "swan": {
        "label": "SWAN",
        "pack": "SWAN_FULLSET",
        "fbx": "SWAN_MANUKA/**/FBX/*.fbx",
        "kind": "full",
        "variant_glob": "SWAN_MANUKA/**/SWAN/MANUKA/*.prefab",
        "labels": {"Chuckles": "Buckles", "Bracelets R": "Bracelets"},
        "shrink": {},
        "covers": {"Dress": {**TORSO, **HIPS}},
    },
    "pastelwave": {
        "label": "Pastel Wave",
        "pack": "Siyu_PastelWave_Fullset",
        "fbx": "unity/**/FBX/Manuka_Pastel.fbx",
        "kind": "full",
        # One prefab (black) and a material per colour, like Lemon hair.
        "base_prefab": "Manuka_Pastel",
        "material_variants": "**/Pastel_Wave/Material/PastelWave_*.mat",
        "groups": {"bikini": ["Bikini", "Bikini_NoRope"]},
        "labels": {"Bikini_NoRope": "Bikini (no rope)"},
        "shrink": {},
    },
    "todaybikini": {
        "label": "Today bikini",
        "pack": "Today_manuka_bikini_1.0",
        "fbx": "**/FBX/manuka_bikini.fbx",
        "kind": "full",
        # Its three prefabs differ only in fabric normal maps - one check print
        # each. The colours are the pack's loose textures: one variant each,
        # the shoes following where the pack has them in that colour too.
        "base_prefab": "Manuka_bikini",
        "texture_variants": {
            "glob": "**/TEX/bikini_tex/*.png",
            "skip": r"^normal",
            "material": "bikini_01",
            "follow": {"shoes": "**/TEX/shose_tex/{name}.png"},
        },
        "default_variant": "check_02",
        "shrink": {},
    },
    "succubus": {
        "label": "Succubus bikini",
        "pack": "Zero__Succubus_Bikini_Manuka_v1.0",
        "fbx": "**/Fbx/Manuka/Succubus_Bikini_Manuka.fbx",
        "kind": "full",
        "variants": {"Succubus_Bikini_Manuka": "Default"},
        "default_off": ["SC_Bikini_Tattoo"],
        "labels": {
            "SC_Bikini_Bra": "Top",
            "SC_Bikini_Panty": "Bottom",
            "SC_Bikini_Head_Wing": "Head wings",
            "SC_Bikini_Wing": "Wings",
            "SC_Bikini_Chocker": "Choker",
            "SC_Bikini_Tail": "Tail",
            "SC_Bikini_Tattoo": "Tattoo (solid)",
            "SC_Bikini_Garter": "Garter",
        },
        "shrink": {},
    },
    "frillneko": {
        "label": "Frill neko wear",
        "pack": "_FRILL_NEKO_WEAR_Manuka",
        "fbx": "**/FBX/*.fbx",
        "kind": "full",
        "variant_glob": "**/Prefab/*.prefab",
        "shrink": {},
    },
    "questgear": {
        "label": "Quest Gear",
        "pack": "feathersheep Quest Gear 3",
        "fbx": "**/fbx/Quesgear_manuka.fbx",
        "kind": "full",
        # One prefab (Steam); the pack's other colours are its material folder.
        # Glass is the see-through slot every colour shares, not a colour.
        "base_prefab": "Quesgear_manuka",
        "material_variants": "Quesgear_manuka1.00/**/material/*.mat",
        "material_skip": r"^Glass$",
        "default_variant": "steam",
        "labels": {"BootsCover": "Boot covers", "BackBag": "Backpack"},
        "shrink": {},
        # A crop top and an open coat: the chest is under cloth, the belly is
        # not - sunk with the rest, it showed as a hole (2026-09-29).
        "covers": {"Shirt": CHEST, "Coat": CHEST, "Skirt": HIPS},
        # The coat's sleeves hang from ClothArm bones parented to the shoulder.
        # Unity keeps the arms out in a T-pose, so that works there; Kai drops
        # her arms, and the sleeves stayed up. Parent them to the upper arm.
        "reparent": {"ClothArm.L": "UpperArm_L", "ClothArm.R": "UpperArm_R"},
    },
    "inuinubone": {
        "label": "Inuinubone",
        "pack": "inuinubone",
        "fbx": "inuinubone-manuka/unity/**/inuinubone-manuka.fbx",
        "kind": "full",
        "variants": {"inuinubone-manuka": "Default"},
        "labels": {"long t": "Long tee", "socks1": "Socks", "socks2": "Socks (long)"},
        "groups": {"socks": ["socks1", "socks2"]},
        "shrink": {},
        "covers": {"long t": {**TORSO, **HIPS}},
    },
    # Detective Diary is not here: its Manuka pack has meshes and prefabs but no
    # materials or textures - they are in the pack's shared download, which is
    # not among the files in hand (checked 2026-09-27).
}

# Extras: accessories worn on top of whichever set is on, each switched on or
# off by itself. `hides` names the body's own meshes an extra replaces (a new
# hairstyle hides Manuka's hair; her ears and tail stay). `shade` picks which
# of her MToon materials it borrows the look of.
EXTRAS = {
    "lemonhair": {
        "label": "Lemon hair",
        "pack": "hamanosis_Lemon_hair_Manuka",
        "fbx": "**/FBX/lemon_Manuka.fbx",
        "kind": "full",
        "base_prefab": "Lemon_hair_Manuka",
        "material_variants": "**/Materials/lemon_*.mat",
        "labels": {
            "hair": "Front & crown",
            "back_long": "Back (long)",
            "back_long_side": "Sides (long)",
            "back_short": "Back (short)",
            "back_short_side": "Sides (short)",
            "ahoge1": "Ahoge 1",
            "ahoge2": "Ahoge 2",
        },
        "hides": [
            "Manuka_atama",
            "Manuka_hair_front",
            "Manuka_hair_front_side",
            "Manuka_hair_side",
            "Manuka_hair_bun",
            "Manuka_hair_twin",
        ],
        "shade": "hair",
        "attach_to": "Head",
    },
    "earrings": {
        "label": "O-kidoki earrings",
        "pack": "full set 6アバター対応 [O-kidoki-earring]",
        "fbx": "**/0.FBX/MANUKA.fbx",
        "kind": "full",
        "variants": {
            f"**/MANUKA/{c}/MANUKA.prefab": c.capitalize()
            for c in ("white", "black", "pink", "blue", "purple", "red")
        },
        "labels": {"L_ring.001": "Left", "R_ring.001": "Right"},
        "shade": "costume",
        "attach_to": "Head",
    },
}

EXTRAS |= {
    # -- batch 2, 2026-09-28 -------------------------------------------------
    "bloomhair": {
        "label": "Bloom braid bun",
        "pack": "Bloom_braid_bun_Hair",
        "fbx": "**/Bloom hair MANUKA.fbx",
        "kind": "full",
        "variants": {"Bloom hair MANUKA": "Default"},
        "labels": {
            "DANGO": "Bun",
            "DANGO Side Back": "Side bun (back)",
            "DANGO Side Front": "Side bun (front)",
        },
        "hides": [
            "Manuka_atama",
            "Manuka_hair_front",
            "Manuka_hair_front_side",
            "Manuka_hair_side",
            "Manuka_hair_bun",
            "Manuka_hair_twin",
        ],
        "shade": "hair",
        "attach_to": "Head",
    },
    "softlonghair": {
        "label": "Soft long hair",
        "pack": "Long_Shoft_Hair",
        "fbx": "**/O FBX/Manuka FBX.fbx",
        "kind": "full",
        "base_prefab": "Manuka Soft",
        "material_variants": "**/Soft Long Hair/Materials/*.mat",
        "hides": [
            "Manuka_atama",
            "Manuka_hair_front",
            "Manuka_hair_front_side",
            "Manuka_hair_side",
            "Manuka_hair_bun",
            "Manuka_hair_twin",
        ],
        "shade": "hair",
        "attach_to": "Head",
    },
    "doggy": {
        "label": "Doggy ears & tail",
        "pack": "_Luu+rium_Doggy_set_v1.0.0",
        "fbx": "unity/**/Doggy set/FBX/Doggy_set.fbx",
        "kind": "full",
        "variants": {
            "Retriever": "Retriever",
            "Shiba_tail": "Shiba",
            "dalmatian_set": "Dalmatian",
        },
        "labels": {"retriever_ear": "Ears", "retriever_tail": "Tail"},
        "shade": "costume",
    },
    "platformshoes": {
        "label": "Platform canvas shoes",
        "pack": "Platform_Canvas_Shoes",
        "fbx": "**/MANUKA/FBX/*.fbx",
        "kind": "full",
        "variants": {"MANUKA_001_Platform Canvas Shoes": "Default"},
        "labels": {"upper2_low": "Shoes"},
        "shade": "costume",
    },
    "questhat": {
        "label": "Quest Gear hat",
        "pack": "feathersheep Quest Gear 3",
        "fbx": "Quesgear_manuka1.00/**/fbx/QuesgearHat.fbx",
        "kind": "full",
        # The same colours as the set, so the hat can match the coat.
        "base_prefab": "QuesgearHat",
        "material_variants": "Quesgear_manuka1.00/**/material/*.mat",
        "material_skip": r"^Glass$",
        "default_variant": "steam",
        # The prefab's root: m_LocalPosition y -0.1187 (Unity y is up).
        "offset": [0, 0, -0.1187],
        "shade": "costume",
        "attach_to": "Head",
    },
}

# Her whole body, from the pack's FBX. MANUKA.vrm was exported with the skin
# under her uniform deleted - the lower legs are two seam strips a centimetre
# wide - so any outfit that shows her legs showed nothing. The runtime wears this
# body instead of the VRM's whenever a set is on (outfits.js `_wearBody`).
BODY = {
    "pack": "MANUKA_ver1.02",
    "fbx": "**/FBX/MANUKA.fbx",
    "mesh": "Manuka_body",
    "material": "**/Materials/lilToon/Manuka_body.mat",
}

guids = load_guids(EX)


def pretty(name: str) -> str:
    return re.sub(r"[_\s　]+", " ", name).strip().capitalize()


def mat_info(
    mat_guid: str, texture: Path | None = None, sheen_strength: float = 0.0
) -> tuple[str, dict]:
    """(bake key, {texture, tint}) for a Unity material guid.

    `texture` replaces the material's main texture (`texture_variants`), and
    `sheen_strength` bakes in its reflection colour (`sheen`).
    """
    mat = guids.get(mat_guid)
    if not mat or not mat.exists():
        return "missing-808080", {"texture": None, "tint": [0.5, 0.5, 0.5]}
    tex_guid = main_texture(mat)
    tex = texture or (guids.get(tex_guid) if tex_guid else None)
    tint = base_color(mat)
    # Opaque in Unity means the texture's alpha is not transparency (lilToon
    # uses it for masks); baked solid, or a cutout would erase whole garments.
    alpha = alpha_mode(mat)
    lil = lil_layers(mat)
    layers = []
    for layer in lil["layers"]:
        path = guids.get(layer["texture"])
        if path and path.exists():
            layers.append(
                {"texture": str(path), "color": layer["color"], "blend": layer["blend"]}
            )
    entry = {
        "texture": str(tex) if tex and tex.exists() else None,
        "tint": tint,
        "alpha": alpha,
        "hsvg": lil["hsvg"],
        "layers": layers,
    }
    reflection = sheen(mat) if sheen_strength else None
    if reflection:
        entry["sheen"] = [round(v * sheen_strength, 4) for v in reflection]
    mask = alpha_mask(mat)
    if mask and guids.get(mask["texture"]) and guids[mask["texture"]].exists():
        entry["alpha"] = "clip"
        entry["alpha_mask"] = {**mask, "texture": str(guids[mask["texture"]])}
    stem = (
        re.sub(r"[^A-Za-z0-9_-]+", "_", tex.stem) if tex and tex.exists() else "solid"
    )
    # Named by content, so identical materials in different packs/variants share
    # one file and a changed recipe never reuses a stale one.
    digest = hashlib.sha1(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:10]
    return f"{stem}-{digest}", entry


def fbx_info(fbx: Path) -> dict:
    out = Path("/tmp/kaitts") / f"fbxinfo-{abs(hash(str(fbx)))}.json"
    subprocess.run(
        [
            str(BLENDER),
            "-b",
            "--python",
            str(HERE / "fbx_slots.py"),
            "--",
            str(out),
            str(fbx),
        ],
        check=True,
        capture_output=True,
    )
    return json.loads(out.read_text(encoding="utf-8"))[str(fbx)]


METAL = re.compile(r"silver|gold|metal|chain|steel|chrome|iron|ring|pearl", re.I)


def order_slots(
    unity_names: list[str],
    unity_keys: list[str],
    blender_slots: list,
    slot_faces: list[int] | None = None,
) -> list[str]:
    """Unity lists a renderer's materials in its submesh order; Blender's slots
    may differ. Pair them by name where the names say.

    Where they do not ("Material.006"), a metal material goes to the smallest
    slot left: trim is the buttons and buckles, never the shirt. Position
    decides only what is left after that. The Punk corset's shirt got its
    silver on 8104 vertices and its print on 48 buttons before this, and both
    styles looked like the same plain shirt.
    """
    n = len(blender_slots)
    if n <= 1 or len(unity_keys) <= 1:
        return unity_keys[: max(1, n)]
    result: list = [None] * n
    left = list(range(len(unity_keys)))
    for si, slot in enumerate(blender_slots):
        s = re.sub(r"\.\d+$", "", (slot or "")).lower()
        pick = next(
            (
                i
                for i in left
                if s and (s in unity_names[i].lower() or unity_names[i].lower() in s)
            ),
            None,
        )
        if pick is not None:
            result[si] = unity_keys[pick]
            left.remove(pick)
    open_slots = [si for si in range(n) if result[si] is None]
    if slot_faces and len(slot_faces) == n and left and open_slots:
        metal = [i for i in left if METAL.search(unity_names[i])]
        by_size = sorted(open_slots, key=lambda si: slot_faces[si])
        for i in metal:
            if len(by_size) <= len([j for j in left if j not in metal]):
                break  # leave a slot for every cloth material
            si = by_size.pop(0)
            result[si] = unity_keys[i]
            open_slots.remove(si)
            left.remove(i)
    for si in open_slots:
        if not left:
            left = list(range(len(unity_keys)))
        result[si] = unity_keys[left.pop(0)]
    return result


def _mesh_key(name: str) -> str:
    """A mesh name with FBX/Blender noise removed, for matching prefab names:
    Lemon hair's prefab says `back_long_side`, its FBX `back long side.002`."""
    return re.sub(r"[\s_　]+", "_", re.sub(r"\.\d+$", "", name)).strip("_").lower()


def resolve_mesh(name: str, meshes_info: dict) -> str | None:
    if name in meshes_info:
        return name
    key = _mesh_key(name)
    hits = [m for m in meshes_info if _mesh_key(m) == key]
    return hits[0] if len(hits) == 1 else None


def build_full(cfg, pack, meshes_info, bake):
    variants, parts_seen = {}, {}
    plan = list(cfg.get("variants", {}).items())
    # A folder of colourway prefabs (Alluring's nine, Itazura Devil's eighteen)
    # is listed by glob rather than by hand; `variant_strip` trims the part of
    # the name every one of them shares.
    if cfg.get("variant_glob"):
        strip = re.compile(cfg.get("variant_strip") or r"(?!)")
        for found in sorted(pack.glob(cfg["variant_glob"])):
            plan.append((found, pretty(strip.sub("", found.stem))))
    # A pack with one prefab but a folder of colour materials (Lemon hair: nine
    # hair colours) gets a variant per material, worn on the prefab's meshes.
    swap, colour_mats = {}, set()
    if cfg.get("material_variants"):
        base = cfg["base_prefab"]
        skip = re.compile(cfg.get("material_skip") or r"(?!)")
        for mat in sorted(pack.glob(cfg["material_variants"])):
            guid = next((g for g, p in guids.items() if p == mat), None)
            if guid and not skip.search(mat.stem):
                label = mat.stem.split("_", 1)[-1].replace("_", " ")
                vid = re.sub(r"\W+", "_", label).strip("_").lower()
                swap[vid] = guid
                colour_mats.add(guid)
                plan.append((base, label, vid))
    # A pack whose colours are loose textures (Today bikini): a variant per
    # texture, put in place of one material's main texture - and of others'
    # where the pack has that colour for them too (`follow`).
    retex = {}
    if cfg.get("texture_variants"):
        tv = cfg["texture_variants"]
        skip = re.compile(tv.get("skip") or r"(?!)")
        for tex in sorted(pack.glob(tv["glob"])):
            if skip.search(tex.stem):
                continue
            vid = re.sub(r"\W+", "_", tex.stem).strip("_").lower()
            over = {tv["material"]: tex}
            for mat_stem, pattern in tv.get("follow", {}).items():
                hit = next(pack.glob(pattern.format(name=tex.stem)), None)
                if hit:
                    over[mat_stem] = hit
            retex[vid] = over
            plan.append((cfg["base_prefab"], pretty(tex.stem), vid))
    for item in plan:
        stem, label = item[0], item[1]
        if isinstance(stem, Path):  # found by `variant_glob`
            prefab, slug = stem, label
        else:
            # A key may be a path glob when a pack names every colour's prefab
            # the same (the earrings: MANUKA/pink/MANUKA.prefab, MANUKA/red/...).
            by_path = "/" in stem
            slug = label if by_path else stem
            prefab = next(pack.glob(stem if by_path else f"**/{stem}.prefab"))
        vid = item[2] if len(item) > 2 else re.sub(r"\W+", "_", slug).strip("_").lower()
        p = read_prefab(prefab)
        textures, parts, shapes = {}, {}, {}
        for r in p.renderers:
            mesh = resolve_mesh(r.name, meshes_info)
            if not mesh:
                continue
            r.name = mesh
            # A colour material takes the place of the colour slots only: Quest
            # Gear's skirt keeps its see-through Glass slot in every colour.
            if vid in swap:
                mats = [swap[vid] if g in colour_mats else g for g in r.materials]
                r.materials = mats or [swap[vid]]
            over = retex.get(vid, {})
            infos = [
                mat_info(
                    g,
                    over.get(guids[g].stem) if g in guids else None,
                    cfg.get("sheen", 0.0),
                )
                for g in r.materials
            ] or [mat_info("")]
            for key, entry in infos:
                bake[key] = entry
            names = [guids[g].stem if g in guids else "" for g in r.materials]
            keys = order_slots(
                names,
                [k for k, _ in infos],
                meshes_info[r.name]["slots"],
                meshes_info[r.name].get("slot_faces"),
            )
            textures[r.name] = [f"tex/{k}.webp" for k in keys]
            parts[r.name] = r.active
            parts_seen.setdefault(r.name, r.active)
            # Every renderer is listed, even with nothing set, so switching
            # variant also releases the previous one's shapes.
            shapes[r.name] = named_shapes(
                meshes_info[r.name], dict(enumerate(r.shapes))
            )
        variants[vid] = {
            "label": label,
            "textures": textures,
            "parts": parts,
            "shapes": shapes,
        }
        # `tone`: a colourway lit a step down (Itazura's white - outfits.js).
        if vid in cfg.get("tone", {}):
            variants[vid]["tone"] = cfg["tone"][vid]
    return variants, list(parts_seen)


def named_shapes(mesh_info: dict, weights: dict) -> dict:
    """Unity blend shape weights (index -> 0..100) as {shape key name: 0..1}.

    These are how a pack fits its garments: K-Style sets shape 0 to 100 on
    almost every mesh (its fit to Manuka) and tucks the shirt in or out by
    style. Left at zero, layers clip through each other.
    """
    names = mesh_info.get("shapes", [])
    return {
        names[i]: round(w / 100.0, 4)
        for i, w in sorted(weights.items())
        if w > 0 and i < len(names)
    }


def role_of(mat_name: str, roles) -> str:
    low = mat_name.lower()
    for prefix, role in roles:
        if low.startswith(prefix.lower()):
            return role
    return roles[-1][1]


def build_override(cfg, pack, meshes_info, bake):
    roles = cfg["roles"]
    skip = re.compile(cfg["skip_prefabs"]) if cfg.get("skip_prefabs") else None
    prefabs = sorted(
        p for p in pack.glob(cfg["prefabs"]) if not (skip and skip.search(p.stem))
    )
    # Which mesh each hashed fileID is: match the kinds of material an override
    # puts in its slots against the kinds each FBX mesh's slots hold.
    sig = {
        m: sorted((s or "").lower() for s in d["slots"]) for m, d in meshes_info.items()
    }
    fid_mesh, taken = {}, set()
    for prefab in prefabs:
        for fid, o in sorted(read_prefab(prefab).overrides.items()):
            mats = [o["materials"][k] for k in sorted(o.get("materials", {}))]
            if not mats or fid in fid_mesh:
                continue
            want = sorted(
                role_of(guids[g].stem if g in guids else "", roles).lower()
                for g in mats
            )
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
            by_role = {
                role_of(guids[g].stem if g in guids else "", roles).lower(): k
                for g, (k, _) in zip(mats, infos, strict=False)
            }
            slots = meshes_info[mesh]["slots"] or [None]
            textures[mesh] = [
                f"tex/{by_role.get((s or '').lower(), infos[0][0])}.webp" for s in slots
            ]
        # Meshes a variant does not override take the role's texture from any
        # mesh that shares it (ANEMONE's pattern covers every "cloth" mesh).
        role_tex = {}
        for mesh, files in textures.items():
            for s, f in zip(meshes_info[mesh]["slots"] or [None], files, strict=False):
                role_tex.setdefault((s or "").lower(), f)
        for mesh, d in meshes_info.items():
            if mesh not in textures:
                slots = d["slots"] or [None]
                if all((s or "").lower() in role_tex for s in slots):
                    textures[mesh] = [role_tex[(s or "").lower()] for s in slots]
        vid = re.sub(r"\W+", "_", prefab.stem).strip("_").lower()
        variants[vid] = {
            "label": pretty(prefab.stem.replace("DarkAlice_", "No. ")),
            "textures": textures,
            "shapes": shapes,
        }
    unresolved = [m for m in meshes_info if m not in fid_mesh.values()]
    return variants, list(meshes_info), fid_mesh, unresolved


def build(set_id: str, cfg: dict, out_root: Path = OUT) -> dict:
    pack = EX / cfg["pack"]
    fbx = next(pack.glob(cfg["fbx"]))
    meshes_info = fbx_info(fbx)
    bake: dict = {}
    notes = []
    if cfg["kind"] == "full":
        variants, meshes = build_full(cfg, pack, meshes_info, bake)
    else:
        variants, meshes, fid_mesh, unresolved = build_override(
            cfg, pack, meshes_info, bake
        )
        if unresolved:
            notes.append(f"no override matched: {unresolved}")
    default_vid = cfg.get("default_variant")
    if default_vid not in variants:
        default_vid = next(iter(variants))
    default = variants[default_vid]["textures"]
    spec_meshes = {}
    for m in meshes:
        files = default.get(m)
        if not files:  # never textured by any variant: take the first that has it
            files = next(
                (v["textures"][m] for v in variants.values() if m in v["textures"]),
                None,
            )
        if not files:
            bake.setdefault(
                "solid-bfbfbf", {"texture": None, "tint": [0.75, 0.75, 0.75]}
            )
            files = ["tex/solid-bfbfbf.webp"]
        spec_meshes[m] = [Path(f).stem for f in files]
    out = out_root / set_id
    spec = {
        "fbx": str(fbx),
        "out_glb": str(out / "outfit.glb"),
        "tex_dir": str(out / "tex"),
        "max_tex": 1024,
        "bake": bake,
        "meshes": spec_meshes,
    }
    if cfg.get("offset"):
        spec["offset"] = cfg["offset"]
    if cfg.get("reparent"):
        spec["reparent"] = cfg["reparent"]
    # Only the shape keys some variant sets are worth sending: the rest are
    # the pack's fitting sliders for other bodies, and Alluring carried 2.4 MB
    # of them that nothing ever moved.
    keep: dict[str, set] = {}
    for v in variants.values():
        for mesh, shapes in v.get("shapes", {}).items():
            keep.setdefault(mesh, set()).update(shapes)
    spec["keep_shapes"] = {m: sorted(s) for m, s in keep.items()}
    # KAI_WARDROBE_DRACO=0 builds uncompressed, for a page that predates the
    # decoder (outfits.js) - the output directory is the live one.
    spec["draco"] = os.environ.get("KAI_WARDROBE_DRACO", "1") != "0"
    if cfg.get("attach_to"):
        # An accessory with no body bones of its own: graft it onto Manuka's.
        spec["base_armature"] = str(
            next(EX.glob("MANUKA_ver1.02/unity/**/FBX/MANUKA.fbx"))
        )
        spec["attach_to"] = cfg["attach_to"]
    spec_path = Path("/tmp/kaitts") / f"spec-{set_id}.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    run = subprocess.run(
        [
            str(BLENDER),
            "-b",
            "--python",
            str(HERE / "convert_outfit.py"),
            "--",
            str(spec_path),
        ],
        capture_output=True,
        text=True,
    )
    result = next(
        (line for line in run.stdout.splitlines() if line.startswith("RESULT ")), None
    )
    if not result:
        raise RuntimeError(
            f"{set_id}: conversion failed\n{run.stdout[-2000:]}\n{run.stderr[-2000:]}"
        )

    groups = {m: g for g, ms in cfg.get("groups", {}).items() for m in ms}
    labels = cfg.get("labels", {})
    first_parts = variants[default_vid].get("parts", {})
    parts = {}
    for m in meshes:
        part = {"label": labels.get(m, pretty(m)), "meshes": [m]}
        if m in groups:
            part["group"] = groups[m]
        # `default_off`: parts that are worn only when asked for (the Succubus
        # tattoo, a decal cut out by its alpha mask).
        if first_parts.get(m) is False or m in cfg.get("default_off", ()):
            part["default"] = False
        # `covers`: the body areas this piece hides, pulled in only while it
        # is worn - so a revealing set, or a top switched off, shows the body
        # whole instead of a chest shrunk for cloth that is not there.
        if m in cfg.get("covers", {}):
            part["shrink"] = cfg["covers"][m]
        parts[m] = part
    for v in variants.values():
        v.pop("_keys", None)
    # `version` busts the week-long cache the model mount sets: a rebuilt set
    # keeps its file names, and without this browsers would keep the old one.
    entry = {
        "label": cfg["label"],
        "file": "outfit.glb",
        "version": int(time.time()),
        "defaultVariant": default_vid,
        "shrink": cfg.get("shrink", {}),
        "parts": parts,
        "variants": variants,
    }
    if cfg.get("hides"):
        entry["hides"] = cfg["hides"]
    if cfg.get("shade"):
        entry["shade"] = cfg["shade"]
    print(
        f"{set_id}: {len(variants)} variants, {len(parts)} parts, "
        f"{len(bake)} textures, "
        f"{json.loads(result[7:])['size'] // 1024} KB"
        + (f"  NOTE {notes}" if notes else "")
    )
    return entry


def build_body(out_root: Path = OUT) -> dict:
    """The complete `Manuka_body`, with its shape keys and her lilToon skin."""
    pack = EX / BODY["pack"]
    fbx = next(pack.glob(BODY["fbx"]))
    mat = next(pack.glob(BODY["material"]))
    # The material's own .meta names its guid; the pack map may list the
    # asset under another copy of the same path.
    meta = mat.with_name(mat.name + ".meta").read_text(encoding="utf-8")
    guid = re.search(r"guid: ([0-9a-f]{32})", meta).group(1)
    key, entry = mat_info(guid)
    out = out_root / "_body"
    spec = {
        "fbx": str(fbx),
        "out_glb": str(out / "outfit.glb"),
        "tex_dir": str(out / "tex"),
        "max_tex": 2048,  # skin is seen close up
        "bake": {key: entry},
        "meshes": {BODY["mesh"]: [key]},
    }
    spec_path = Path("/tmp/kaitts") / "spec-_body.json"
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    run = subprocess.run(
        [
            str(BLENDER),
            "-b",
            "--python",
            str(HERE / "convert_outfit.py"),
            "--",
            str(spec_path),
        ],
        capture_output=True,
        text=True,
    )
    if not any(line.startswith("RESULT ") for line in run.stdout.splitlines()):
        raise RuntimeError(f"body: conversion failed\n{run.stdout[-2000:]}")
    print(f"body: {BODY['mesh']} from {fbx.name}")
    return {"file": "outfit.glb", "version": int(time.time()), "mesh": BODY["mesh"]}


def main(argv):
    wanted = argv or ["body", *SETS, *EXTRAS]
    index_path = OUT / "index.json"
    index = (
        json.loads(index_path.read_text(encoding="utf-8"))
        if index_path.exists()
        else {}
    )
    index.setdefault("sets", {})
    index.setdefault("extras", {})
    for item in wanted:
        if item == "body":
            index["body"] = build_body()
        elif item in SETS:
            index["sets"][item] = build(item, SETS[item])
        elif item in EXTRAS:
            # Extras live under _extras/ so an id can never collide with a set.
            index["extras"][item] = build(item, EXTRAS[item], OUT / "_extras")
        else:
            raise SystemExit(f"unknown set or extra: {item}")
    OUT.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        "index:",
        index_path,
        "sets",
        sorted(index["sets"]),
        "extras",
        sorted(index["extras"]),
    )


if __name__ == "__main__":
    main(sys.argv[1:])
