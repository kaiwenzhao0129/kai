"""Prompts live in files, not in code.

The spec requires prompts be separated from code so they can be edited, diffed
and reviewed without touching Python. They are packaged as data and read through
`importlib.resources`, so this works from an installed wheel as well as a source
checkout.
"""

from __future__ import annotations

from importlib import resources
from typing import Final

_PACKAGE: Final = "kai.brain.prompts"
DEFAULT_SYSTEM: Final = "default_system.md"


def load(name: str = DEFAULT_SYSTEM) -> str:
    """Read a prompt by filename. Raises FileNotFoundError if absent."""
    try:
        return (
            resources.files(_PACKAGE).joinpath(name).read_text(encoding="utf-8")
        ).strip()
    except (FileNotFoundError, ModuleNotFoundError) as exc:
        raise FileNotFoundError(f"no prompt named {name!r}") from exc


def available() -> list[str]:
    """Filenames of every packaged prompt."""
    return sorted(
        entry.name
        for entry in resources.files(_PACKAGE).iterdir()
        if entry.name.endswith(".md")
    )
