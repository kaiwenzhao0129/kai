"""Print what each outfit pack's prefabs say: meshes, on/off, base textures."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from unity import load_guids, main_texture, read_prefab  # noqa: E402

EX = Path.home() / "kai/assets/booth/manuka/extracted"
guids = load_guids(EX)


def tex_of(mat_guid):
    mat = guids.get(mat_guid)
    if not mat or not mat.exists():
        return f"?mat:{mat_guid[:6]}"
    t = main_texture(mat)
    return f"{mat.stem} -> {guids[t].name if t and t in guids else t}"


for pattern in sys.argv[1:]:
    for path in sorted(EX.glob(pattern)):
        p = read_prefab(path)
        print(
            f"== {path.relative_to(EX)}  "
            f"renderers={len(p.renderers)} overrides={len(p.overrides)}"
        )
        for r in p.renderers:
            print(
                f"   {'ON ' if r.active else 'off'} {r.name}: "
                + "; ".join(tex_of(m) for m in r.materials)
            )
        for fid, o in list(p.overrides.items())[:40]:
            if o.get("materials") or "active" in o:
                mats = "; ".join(tex_of(g) for g in o.get("materials", {}).values())
                print(f"   ovr {fid}: active={o.get('active')} {mats}")
