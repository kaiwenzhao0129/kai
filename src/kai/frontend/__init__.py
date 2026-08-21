"""Frontend — user interaction only.

Not built yet — this package exists so the foundation has a place for it and so
the boundary is written down where an implementer will actually read it.

**This module must not contain** AI logic, memory logic, database access, or tool
execution.

**It will provide** a desktop UI that speaks only to the backend API.

Specification: `specs/03-frontend.md`
"""

from __future__ import annotations

from kai.errors import ModuleNotReadyError

__all__ = ["NAME", "SPEC", "not_ready"]

NAME = "frontend"
SPEC = "specs/03-frontend.md"


def not_ready() -> ModuleNotReadyError:
    """Return the error to raise from any entry point in this module."""
    return ModuleNotReadyError(
        f"The {NAME!r} module is not implemented yet. See {SPEC}."
    )
