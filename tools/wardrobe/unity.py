"""Just enough Unity YAML to read Booth outfit packs without Unity.

A prefab is a stream of YAML documents, each `--- !u!<classID> &<fileID>`.
We need three kinds:
    1    GameObject           m_Name, m_IsActive
    137  SkinnedMeshRenderer  m_GameObject -> which object, m_Materials -> guids
    1001 PrefabInstance       m_Modifications: overrides on an FBX's objects,
                              targeted by fileID (m_IsActive, m_Materials[i])
and materials (.mat), whose `_MainTex`/`_BaseMap` guid is the base texture.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

DOC = re.compile(r"^--- !u!(\d+) &(-?\d+)[^\n]*\n", re.M)
GUID = re.compile(r"guid: ([0-9a-f]{32})")


def yaml_str(raw: str) -> str:
    """A scalar as Unity writes it: plain, or double-quoted with \\uXXXX escapes
    (a name like "Skirt\\u3000pleats" - an ideographic space - arrives quoted)."""
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        try:
            return json.loads(raw)
        except ValueError:
            return raw[1:-1]
    return raw


def docs(text: str):
    heads = list(DOC.finditer(text))
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        yield int(m.group(1)), m.group(2), text[m.end() : end]


@dataclass
class Renderer:
    name: str
    active: bool
    materials: list[str]  # material guids, one per slot
    shapes: list[float] = field(
        default_factory=list
    )  # blend shape weights, 0-100, FBX order


@dataclass
class Prefab:
    path: Path
    renderers: list[Renderer] = field(default_factory=list)
    # PrefabInstance overrides: fileID -> {"active": bool, "materials": {slot: guid}}
    overrides: dict[str, dict] = field(default_factory=dict)
    source: str | None = None  # guid of the instanced FBX/prefab


def read_prefab(path: Path) -> Prefab:
    text = path.read_text(encoding="utf-8", errors="replace")
    objects: dict[str, tuple[str, bool]] = {}
    smrs: list[tuple[str, list[str]]] = []
    prefab = Prefab(path)
    for cls, fid, body in docs(text):
        if cls == 1:
            name = re.search(r"m_Name: (.*)", body)
            act = re.search(r"m_IsActive: (\d)", body)
            objects[fid] = (
                yaml_str(name.group(1)) if name else "?",
                bool(act and act.group(1) == "1"),
            )
        elif cls == 137:
            go = re.search(r"m_GameObject: \{fileID: (-?\d+)\}", body)
            mats = (
                body.split("m_Materials:", 1)[1].split("m_StaticBatchInfo", 1)[0]
                if "m_Materials:" in body
                else ""
            )
            # Shape key weights: how a garment is tucked/shrunk to sit under
            # another (a shirt inside a jacket). Without them, layers clip.
            shapes = []
            if "m_BlendShapeWeights:" in body:
                block = body.split("m_BlendShapeWeights:", 1)[1]
                block = re.split(r"\n  m_\w+", block, maxsplit=1)[0]
                shapes = [
                    float(x) for x in re.findall(r"^\s*- ([\d.eE+-]+)\s*$", block, re.M)
                ]
            smrs.append((go.group(1) if go else "", GUID.findall(mats), shapes))
        elif cls == 1001:
            src = re.search(
                r"m_SourcePrefab: \{fileID: -?\d+, guid: ([0-9a-f]{32})", body
            )
            prefab.source = src.group(1) if src else None
            for mod in re.finditer(
                # Unity wraps long flow mappings, so `type: 3}` may be on its own line.
                r"- target: \{fileID: (-?\d+), guid: [0-9a-f]{32},\s*type: \d+\}\s*\n"
                r"\s*propertyPath: ([^\n]+)\n\s*value: ([^\n]*)\n"
                r"\s*objectReference: \{([^}]*)\}",
                body,
            ):
                target, prop, value, ref = mod.groups()
                o = prefab.overrides.setdefault(target, {"materials": {}})
                if prop.strip() == "m_IsActive":
                    o["active"] = value.strip() == "1"
                elif prop.startswith("m_Materials.Array.data["):
                    slot = int(prop.split("[")[1].split("]")[0])
                    g = GUID.search(ref)
                    if g:
                        o["materials"][slot] = g.group(1)
                elif prop.strip() == "m_Name":
                    o["name"] = value.strip()
                elif prop.startswith("m_BlendShapeWeights.Array.data["):
                    i = int(prop.split("[")[1].split("]")[0])
                    o.setdefault("shapes", {})[i] = float(value)
                elif prop.startswith("m_AABB.m_Extent."):
                    # The renderer's bounds: the one clue to WHICH mesh an
                    # override (keyed by an opaque hashed fileID) is about.
                    o.setdefault("extent", {})[prop[-1]] = float(value)
    for go, mats, shapes in smrs:
        name, active = objects.get(go, ("?", True))
        prefab.renderers.append(Renderer(name, active, mats, shapes))
    return prefab


def main_texture(mat_path: Path) -> str | None:
    """guid of a material's base texture.

    lilToon, Poiyomi and Standard all use one of these keys."""
    text = mat_path.read_text(encoding="utf-8", errors="replace")
    for key in ("_MainTex", "_BaseMap", "_BaseColorMap"):
        m = re.search(
            rf"- {key}:\s*\n\s*m_Texture: \{{fileID: \d+, guid: ([0-9a-f]{{32}})", text
        )
        if m:
            return m.group(1)
    return None


def _tex_guid(text: str, key: str) -> str | None:
    m = re.search(
        rf"- {key}:\s*\n\s*m_Texture: \{{fileID: \d+, guid: ([0-9a-f]{{32}})", text
    )
    return m.group(1) if m else None


def _float(text: str, key: str, default: float) -> float:
    m = re.search(rf"- {key}: ([\d.eE+-]+)\s*\n", text)
    return float(m.group(1)) if m else default


def _rgba(text: str, key: str, default):
    m = re.search(
        rf"- {key}: \{{r: ([\d.eE+-]+), g: ([\d.eE+-]+), "
        r"b: ([\d.eE+-]+), a: ([\d.eE+-]+)",
        text,
    )
    return [float(m.group(i)) for i in (1, 2, 3, 4)] if m else list(default)


def sheen(mat_path: Path) -> list[float] | None:
    """lilToon's reflection colour, when the material turns reflection on.

    Some colourways differ *only* there: Itazura Devil's "purple4" is its black
    cloth with a purple sheen, and read as plain black without it.
    """
    text = mat_path.read_text(encoding="utf-8", errors="replace")
    if _float(text, "_UseReflection", 0.0) < 0.5:
        return None
    rgba = _rgba(text, "_ReflectionColor", ())
    return [float(v) for v in rgba[:3]] if rgba else None


def lil_layers(mat_path: Path) -> dict:
    """The parts of a lilToon material that decide its colour, as guids/values.

    lilToon does more than texture x colour: `_MainTexHSVG` adjusts the base
    (hue, saturation, value, gamma), and up to two more texture layers are
    composited over it (`_Main2ndTex`, `_Main3rdTex`, each with a colour and a
    blend mode). K-Style draws whole regions of its garments on the 3rd layer.
    """
    text = mat_path.read_text(encoding="utf-8", errors="replace")
    layers = []
    for n in ("2nd", "3rd"):
        if _float(text, f"_UseMain{n}Tex", 0) >= 0.5:
            g = _tex_guid(text, f"_Main{n}Tex")
            if g:
                layers.append(
                    {
                        "texture": g,
                        "color": _rgba(
                            text,
                            f"_Color{n}",
                            _rgba(text, f"_Main{n}Color", (1, 1, 1, 1)),
                        ),
                        "blend": int(_float(text, f"_Main{n}TexBlendMode", 0)),
                    }
                )
    return {"hsvg": _rgba(text, "_MainTexHSVG", (0, 1, 1, 1)), "layers": layers}


def alpha_mask(mat_path: Path) -> dict | None:
    """lilToon's separate alpha mask, if the material uses one.

    Lemon hair is "opaque" by _TransparentMode yet cuts its strands out with
    `_AlphaMask` (mode 1 = replace) on a cutout shader - so a configured mask,
    not the mode, is what says a material has transparency.
    """
    text = mat_path.read_text(encoding="utf-8", errors="replace")
    mode = int(_float(text, "_AlphaMaskMode", 0))
    guid = _tex_guid(text, "_AlphaMask")
    if not mode or not guid:
        return None
    return {
        "texture": guid,
        "mode": mode,
        "scale": _float(text, "_AlphaMaskScale", 1.0),
        "value": _float(text, "_AlphaMaskValue", 0.0),
    }


def base_color(mat_path: Path) -> list[float]:
    """The material's `_Color` (lilToon/Standard tint), rgb 0..1. White if unset."""
    text = mat_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(
        r"- _Color: \{r: ([\d.eE+-]+), g: ([\d.eE+-]+), b: ([\d.eE+-]+)", text
    )
    return [float(m.group(i)) for i in (1, 2, 3)] if m else [1.0, 1.0, 1.0]


def alpha_mode(mat_path: Path) -> str:
    text = mat_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"- _TransparentMode: (\d+)", text)
    mode = int(m.group(1)) if m else 0
    return {0: "opaque", 1: "clip", 2: "blend"}.get(mode, "blend")


def load_guids(extracted: Path) -> dict[str, Path]:
    raw = json.loads((extracted / "guid_map_all.json").read_text(encoding="utf-8"))
    return {g: extracted / p for g, p in raw.items()}
