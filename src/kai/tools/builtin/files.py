"""File tools, confined to the configured roots."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kai.errors import ToolInputError
from kai.tools.base import Parameter, Permission, Result
from kai.tools.paths import resolve_within

MAX_READ_BYTES = 100_000
MAX_WRITE_BYTES = 100_000


def _describe_roots(allowed: tuple[Path, ...]) -> str:
    """Name the directories a tool may touch, for the model to read.

    Without this the description says "inside the allowed paths" and never says
    which, so a model proposes a bare filename that resolves against the
    backend's working directory and is refused. Telling it costs a few tokens
    once per turn and saves a whole run.
    """
    if not allowed:
        return " No directories are configured, so this will refuse everything."
    return " Allowed directories: " + ", ".join(str(root) for root in allowed) + "."


class _Confined:
    """Shared by the file tools: they all resolve a `path` the same way."""

    _allowed: tuple[Path, ...]

    def resolve_target(self, arguments: Mapping[str, Any]) -> str:
        """Where this call would actually read or write.

        Used for the summary a person approves and for grouping writes that
        collide - see `tools/base.py::target_of`.
        """
        return str(resolve_within(str(arguments["path"]), self._allowed))


class ListDirectory(_Confined):
    name = "list_directory"
    description = "List the entries of a directory inside the allowed paths."
    """Replaced per instance in `__init__` with the actual roots named."""
    permission = Permission.READ
    parameters = (
        Parameter(name="path", description="Directory to list", required=True),
    )

    def __init__(self, allowed: tuple[Path, ...]) -> None:
        self._allowed = allowed
        self.description = type(self).description + _describe_roots(allowed)

    def run(self, arguments: Mapping[str, Any]) -> Result:
        target = resolve_within(str(arguments["path"]), self._allowed)
        if not target.is_dir():
            raise ToolInputError(f"not a directory: {target}")

        entries = sorted(
            (
                {
                    "name": entry.name,
                    "type": "dir" if entry.is_dir() else "file",
                    "bytes": entry.stat().st_size if entry.is_file() else None,
                }
                for entry in target.iterdir()
            ),
            key=lambda item: (item["type"] != "dir", item["name"]),
        )
        listing = "\n".join(
            f"{'d' if e['type'] == 'dir' else '-'} {e['name']}" for e in entries
        )
        return Result(
            tool=self.name,
            ok=True,
            output=listing or "(empty)",
            data={"path": str(target), "entries": entries},
        )


class ReadFile(_Confined):
    name = "read_file"
    description = "Read a UTF-8 text file inside the allowed paths."
    """Replaced per instance in `__init__` with the actual roots named."""
    permission = Permission.READ
    parameters = (Parameter(name="path", description="File to read", required=True),)

    def __init__(self, allowed: tuple[Path, ...]) -> None:
        self._allowed = allowed
        self.description = type(self).description + _describe_roots(allowed)

    def run(self, arguments: Mapping[str, Any]) -> Result:
        target = resolve_within(str(arguments["path"]), self._allowed)
        if not target.is_file():
            raise ToolInputError(f"not a file: {target}")

        size = target.stat().st_size
        if size > MAX_READ_BYTES:
            raise ToolInputError(f"file is {size} bytes; the limit is {MAX_READ_BYTES}")
        try:
            text = target.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ToolInputError(f"not UTF-8 text: {target}") from exc

        return Result(
            tool=self.name,
            ok=True,
            output=text,
            data={"path": str(target), "bytes": size},
        )


class WriteFile(_Confined):
    """The one tool in v1 that changes anything.

    It exists mainly so the confirmation path is exercised by something real
    rather than by a test double. Still confined to the allowed roots, still
    size-capped, and it refuses to overwrite silently.
    """

    target = "path"
    """Two writes to one path are two versions of one change, not two changes.
    Declaring it is what lets an approval batch say so."""

    name = "write_file"
    description = "Write a UTF-8 text file inside the allowed paths."
    """Replaced per instance in `__init__` with the actual roots named."""
    permission = Permission.WRITE
    parameters = (
        Parameter(name="path", description="File to write", required=True),
        Parameter(name="content", description="Text to write", required=True),
        Parameter(
            name="overwrite",
            description="Allow replacing an existing file",
            required=False,
            type="boolean",
        ),
    )

    def __init__(self, allowed: tuple[Path, ...]) -> None:
        self._allowed = allowed
        self.description = type(self).description + _describe_roots(allowed)

    def run(self, arguments: Mapping[str, Any]) -> Result:
        content = str(arguments["content"])
        if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
            raise ToolInputError(f"content exceeds {MAX_WRITE_BYTES} bytes")

        target = resolve_within(str(arguments["path"]), self._allowed)
        if target.exists() and not arguments.get("overwrite"):
            raise ToolInputError(f"{target} exists; pass overwrite=true to replace it")
        if target.is_dir():
            raise ToolInputError(f"is a directory: {target}")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return Result(
            tool=self.name,
            ok=True,
            output=f"wrote {len(content)} characters to {target}",
            data={"path": str(target), "characters": len(content)},
        )
