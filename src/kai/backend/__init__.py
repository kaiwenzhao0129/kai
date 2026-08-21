"""Backend - the traffic controller between the frontend and Kai's modules.

**This module must not contain** AI logic of any kind. It validates requests,
routes them to the module that owns the work, and normalises the result.

    Frontend  ->  Backend  ->  Modules

Run it with `kai-backend`, or `python -m kai.backend`.

Specification: `specs/02-backend.md`
"""

from __future__ import annotations

from kai.backend.app import create_app

__all__ = ["create_app", "NAME", "SPEC"]

NAME = "backend"
SPEC = "specs/02-backend.md"
