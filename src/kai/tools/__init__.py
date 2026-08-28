"""Tools - the only path from Kai to real-world actions.

**The AI model never directly controls the computer.** Nothing here hands a
model a callable. A model can at most produce a tool *name* and arguments; the
`ToolManager` decides whether that runs, and a human confirms anything that
changes something.

    AI  ->  ToolManager  ->  approved functions

Off by default (`KAI_TOOLS_ENABLED`), because the backend has no
authentication.

Specification: `specs/06-tools.md`
"""

from __future__ import annotations

from kai.tools.base import (
    Parameter,
    Permission,
    Result,
    Tool,
    describe,
    target_of,
)
from kai.tools.manager import ToolManager, build_manager

__all__ = [
    "Tool",
    "ToolManager",
    "Permission",
    "Parameter",
    "Result",
    "build_manager",
    "describe",
    "target_of",
    "NAME",
    "SPEC",
]

NAME = "tools"
SPEC = "specs/06-tools.md"
