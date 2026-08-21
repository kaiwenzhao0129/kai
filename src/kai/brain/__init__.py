"""Brain — the only module that talks to language models.

Not built yet — this package exists so the foundation has a place for it and so
the boundary is written down where an implementer will actually read it.

**This module must not contain** memory, user interface, speech, or computer-control
logic.

**It will provide** `ask()` so callers never learn which model is running.

Specification: `specs/01-brain.md`
"""

from __future__ import annotations

from kai.errors import ModuleNotReadyError

__all__ = ["NAME", "SPEC", "not_ready"]

NAME = "brain"
SPEC = "specs/01-brain.md"


def not_ready() -> ModuleNotReadyError:
    """Return the error to raise from any entry point in this module."""
    return ModuleNotReadyError(
        f"The {NAME!r} module is not implemented yet. See {SPEC}."
    )
