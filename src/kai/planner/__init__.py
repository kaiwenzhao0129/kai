"""Planner — turns goals into structured, trackable actions.

Not built yet — this package exists so the foundation has a place for it and so
the boundary is written down where an implementer will actually read it.

**This module must not contain** language-model logic; the planner is separate from the
model.

**It will provide** plan creation and task tracking.

Specification: `specs/07-planner.md`
"""

from __future__ import annotations

from kai.errors import ModuleNotReadyError

__all__ = ["NAME", "SPEC", "not_ready"]

NAME = "planner"
SPEC = "specs/07-planner.md"


def not_ready() -> ModuleNotReadyError:
    """Return the error to raise from any entry point in this module."""
    return ModuleNotReadyError(
        f"The {NAME!r} module is not implemented yet. See {SPEC}."
    )
