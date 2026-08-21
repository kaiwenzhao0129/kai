"""Speech — speech-to-text and text-to-speech.

Not built yet — this package exists so the foundation has a place for it and so
the boundary is written down where an implementer will actually read it.

**This module must not contain** AI reasoning, memory, or UI logic.

**It will provide** `listen()` and `speak()`.

Specification: `specs/04-speech.md`
"""

from __future__ import annotations

from kai.errors import ModuleNotReadyError

__all__ = ["NAME", "SPEC", "not_ready"]

NAME = "speech"
SPEC = "specs/04-speech.md"


def not_ready() -> ModuleNotReadyError:
    """Return the error to raise from any entry point in this module."""
    return ModuleNotReadyError(
        f"The {NAME!r} module is not implemented yet. See {SPEC}."
    )
