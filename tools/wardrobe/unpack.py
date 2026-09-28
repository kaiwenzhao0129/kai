"""Unpack every Booth zip (and nested zip, and .unitypackage) for Manuka into
~/kai/assets/booth/manuka/extracted/<pack>/ with the assets' real Unity paths,
then print an inventory. A .unitypackage is a tar.gz of <guid>/{asset,pathname}.
"""

import collections
import contextlib
import io
import os
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path.home() / "kai/assets/booth/manuka"
ZIPS = ROOT / "zips"
OUT = ROOT / "extracted"


def safe(p: str) -> str:
    parts = [x for x in p.replace("\\", "/").split("/") if x not in ("", ".", "..")]
    return "/".join(parts)


def unitypackage(data: bytes, dest: Path) -> list[str]:
    paths = {}
    blobs = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            guid, _, leaf = m.name.lstrip("./").partition("/")
            if leaf == "pathname":
                paths[guid] = (
                    tar.extractfile(m).read().decode("utf-8", "replace").splitlines()[0]
                )
            elif leaf == "asset":
                blobs[guid] = tar.extractfile(m).read()
    written = []
    for guid, rel in paths.items():
        if guid not in blobs:
            continue
        target = dest / safe(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blobs[guid])
        written.append(safe(rel))
    return written


def handle_zip(data: bytes, dest: Path, report: list[str]) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if not (info.flag_bits & 0x800):
                with contextlib.suppress(
                    UnicodeEncodeError, UnicodeDecodeError
                ):  # Japanese names in cp932 zips
                    name = name.encode("cp437").decode("cp932")
            blob = z.read(info)
            low = name.lower()
            if low.endswith(".zip"):
                handle_zip(blob, dest / Path(safe(name)).stem, report)
            elif low.endswith(".unitypackage"):
                report.extend(unitypackage(blob, dest / "unity"))
            else:
                target = dest / "files" / safe(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(blob)
                report.append("files/" + safe(name))


# `unpack.py [pack ...]` unpacks just those; with no arguments, every pack not
# yet extracted. A new batch of downloads then costs its own size, not all 9 GB.
wanted = set(sys.argv[1:])
for zpath in sorted(ZIPS.glob("*.zip")):
    pack = zpath.stem
    dest = OUT / pack
    if (wanted and pack not in wanted) or (not wanted and dest.exists()):
        continue
    report: list[str] = []
    handle_zip(zpath.read_bytes(), dest, report)
    exts = collections.Counter(
        os.path.splitext(r)[1].lower() or "(none)" for r in report
    )
    print(
        f"=== {pack}: {len(report)} files  "
        + " ".join(f"{e}:{n}" for e, n in exts.most_common(8))
    )
    for r in report:
        if (
            r.lower().endswith((".fbx", ".prefab", ".vrm", ".shader"))
            or "lilToon" in r
            and r.endswith(".shader")
        ):
            print("   ", r)
