"""Second pass over the Booth packs: write each asset's .meta beside it and a
guid_map.json per pack ({guid: unity path}), so prefabs and materials - which
refer to everything by GUID and fileID - can be resolved without Unity."""

import contextlib
import io
import json
import tarfile
import zipfile
from pathlib import Path

ROOT = Path.home() / "kai/assets/booth/manuka"
ZIPS, OUT = ROOT / "zips", ROOT / "extracted"


def safe(p):
    return "/".join(
        x for x in p.replace("\\", "/").split("/") if x not in ("", ".", "..")
    )


def unitypackage(data, dest, gmap):
    paths, metas = {}, {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            guid, _, leaf = m.name.lstrip("./").partition("/")
            if leaf == "pathname":
                paths[guid] = (
                    tar.extractfile(m).read().decode("utf-8", "replace").splitlines()[0]
                )
            elif leaf == "asset.meta":
                metas[guid] = tar.extractfile(m).read()
    for guid, rel in paths.items():
        gmap[guid] = str((dest / safe(rel)).relative_to(OUT))
        if guid in metas:
            target = dest / (safe(rel) + ".meta")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(metas[guid])


def walk(data, dest, gmap):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if not (info.flag_bits & 0x800):
                with contextlib.suppress(UnicodeEncodeError, UnicodeDecodeError):
                    name = name.encode("cp437").decode("cp932")
            low = name.lower()
            if low.endswith(".zip"):
                walk(z.read(info), dest / Path(safe(name)).stem, gmap)
            elif low.endswith(".unitypackage"):
                unitypackage(z.read(info), dest / "unity", gmap)


total = {}
for zpath in sorted(ZIPS.glob("*.zip")):
    done = OUT / zpath.stem / "guid_map.json"
    if done.exists():
        # Mapped on an earlier run: reuse it rather than re-reading the zip.
        total.update(json.loads(done.read_text()))
        continue
    gmap = {}
    walk(zpath.read_bytes(), OUT / zpath.stem, gmap)
    if gmap:
        (OUT / zpath.stem / "guid_map.json").write_text(
            json.dumps(gmap, ensure_ascii=False, indent=0)
        )
        total.update(gmap)
(OUT / "guid_map_all.json").write_text(json.dumps(total, ensure_ascii=False, indent=0))
print(len(total), "guids mapped")
