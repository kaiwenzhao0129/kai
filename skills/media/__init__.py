"""A worked example of a skill: search a media library, find likely duplicates.

Read-only on purpose. `move_media` and `delete_media` are the obvious next
tools and are deliberately absent — adding them means raising `max_permission`
in the manifest, which is the moment a person is asked to think about it again.

Everything here is standard library. A skill may declare dependencies in
`requires`, and Kai will check them and refuse to load without them, but it will
never install anything.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kai.tools import Parameter, Permission, Result

EXTENSIONS = frozenset(
    {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".webm", ".mp3", ".flac", ".m4a"}
)

MAX_RESULTS = 200
"""A library can hold tens of thousands of files, and a tool result becomes part
of a prompt. An unbounded listing is a context-window overflow with extra
steps."""

_NOISE = re.compile(
    r"\b(1080p|720p|2160p|4k|x264|x265|hevc|bluray|web-?dl|hdtv|proper|repack"
    r"|remux|aac|dts|ddp?5\.1|extended|remastered|sample|copy|\(\d+\))\b",
    re.IGNORECASE,
)


def _fingerprint(name: str) -> str:
    """What two copies of the same thing have in common.

    Strips the release-tag noise that makes `Film.2019.1080p.BluRay.mkv` and
    `Film (2019) [WEB-DL].mkv` look unrelated to a string comparison. Crude on
    purpose: this is a candidate finder for a human to review, not an authority.
    """
    stem = Path(name).stem.lower()
    stem = _NOISE.sub(" ", stem)
    stem = re.sub(r"[^a-z0-9]+", " ", stem)
    return " ".join(stem.split())


def _walk(root: Path) -> list[Path]:
    found = []
    for directory, _, files in os.walk(root):
        for file in files:
            if Path(file).suffix.lower() in EXTENSIONS:
                found.append(Path(directory) / file)
    return found


class _LibraryTool:
    """Shared plumbing: every tool here works against one configured root."""

    permission = Permission.READ

    def __init__(self, library: Path) -> None:
        self.library = library

    def _require_library(self) -> Result | None:
        if not self.library.is_dir():
            return Result(
                tool=self.name,
                ok=False,
                output=f"the configured library {self.library} is not a directory",
            )
        return None


class SearchMedia(_LibraryTool):
    name = "search_media"
    description = "Find media files in the library whose name matches a query."
    parameters = (
        Parameter(name="query", description="Words to look for", required=True),
    )

    def run(self, arguments: Mapping[str, Any]) -> Result:
        if (problem := self._require_library()) is not None:
            return problem

        query = str(arguments.get("query", "")).strip().lower()
        if not query:
            return Result(tool=self.name, ok=False, output="query is empty")

        words = query.split()
        hits = [
            path
            for path in _walk(self.library)
            if all(word in path.name.lower() for word in words)
        ]
        shown = hits[:MAX_RESULTS]
        listing = "\n".join(str(p.relative_to(self.library)) for p in shown)
        truncated = len(hits) - len(shown)
        tail = f"\n... and {truncated} more" if truncated else ""
        return Result(
            tool=self.name,
            ok=True,
            output=(listing or "nothing matched") + tail,
            data={"matches": len(hits), "shown": len(shown)},
        )


class IdentifyDuplicate(_LibraryTool):
    name = "identify_duplicate"
    description = (
        "List groups of files in the library that look like copies of each "
        "other. Suggests candidates; deletes nothing."
    )
    parameters = ()

    def run(self, arguments: Mapping[str, Any]) -> Result:
        if (problem := self._require_library()) is not None:
            return problem

        groups: dict[str, list[Path]] = {}
        for path in _walk(self.library):
            groups.setdefault(_fingerprint(path.name), []).append(path)

        duplicates = {k: v for k, v in groups.items() if len(v) > 1}
        if not duplicates:
            return Result(
                tool=self.name,
                ok=True,
                output="no likely duplicates found",
                data={"groups": 0},
            )

        lines = []
        for fingerprint, paths in sorted(duplicates.items())[:MAX_RESULTS]:
            lines.append(f"{fingerprint}:")
            for path in sorted(paths):
                size = path.stat().st_size / 1e9 if path.exists() else 0
                lines.append(f"   {path.relative_to(self.library)}  {size:.2f} GB")
        return Result(
            tool=self.name,
            ok=True,
            output="\n".join(lines),
            data={"groups": len(duplicates)},
        )


def tools(settings: Mapping[str, str]):
    """What this skill contributes. Called once, at load."""
    library = Path(settings["library"]).expanduser()
    return [SearchMedia(library), IdentifyDuplicate(library)]
