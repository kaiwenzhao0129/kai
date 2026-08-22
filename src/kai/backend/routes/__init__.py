"""Route modules, one file per concern."""

from __future__ import annotations

from kai.backend.routes import (
    chat,
    memory,
    pending,
    personality,
    plans,
    speech,
    system,
    tools,
)

__all__ = [
    "chat",
    "memory",
    "pending",
    "personality",
    "plans",
    "speech",
    "system",
    "tools",
]
