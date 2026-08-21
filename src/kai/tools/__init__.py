"""Tools — the only path from Kai to real-world actions.

Not built yet — this package exists so the foundation has a place for it and so
the boundary is written down where an implementer will actually read it.

**This module must not contain** direct model access to the computer; every action goes
through an approved, permissioned function.

**It will provide** a tool manager that gates dangerous actions behind confirmation.

Specification: `specs/06-tools.md`
"""

from __future__ import annotations

from kai.errors import ModuleNotReadyError

__all__ = ["NAME", "SPEC", "not_ready"]

NAME = "tools"
SPEC = "specs/06-tools.md"


def not_ready() -> ModuleNotReadyError:
    """Return the error to raise from any entry point in this module."""
    return ModuleNotReadyError(
        f"The {NAME!r} module is not implemented yet. See {SPEC}."
    )
