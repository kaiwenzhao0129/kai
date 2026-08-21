"""Memory — short-term context and long-term recall.

Not built yet — this package exists so the foundation has a place for it and so
the boundary is written down where an implementer will actually read it.

**This module must not contain** AI reasoning or user interaction.

**It will provide** `store()`, `search()`, and `summarize()`.

Specification: `specs/05-memory.md`
"""

from __future__ import annotations

from kai.errors import ModuleNotReadyError

__all__ = ["NAME", "SPEC", "not_ready"]

NAME = "memory"
SPEC = "specs/05-memory.md"


def not_ready() -> ModuleNotReadyError:
    """Return the error to raise from any entry point in this module."""
    return ModuleNotReadyError(
        f"The {NAME!r} module is not implemented yet. See {SPEC}."
    )
