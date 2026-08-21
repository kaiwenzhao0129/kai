"""Frontend - user interaction only.

**This module must not contain** AI logic, memory logic, database access, or
tool execution. It talks to the backend API and nothing else; every network
call lives in `client.py`.

Run it with `kai-desktop`, or `python -m kai.frontend`.

Specification: `specs/03-frontend.md`
"""

from __future__ import annotations

__all__ = ["NAME", "SPEC"]

NAME = "frontend"
SPEC = "specs/03-frontend.md"
