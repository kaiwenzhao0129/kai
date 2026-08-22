"""Path confinement.

Every file tool goes through `resolve_within`. The rule it enforces is simple
and the implementation is short on purpose: `..`, symlinks and absolute paths
are all resolved *before* the check, so the decision is made about the real
destination rather than about the string the caller typed.
"""

from __future__ import annotations

from pathlib import Path

from kai.errors import ToolInputError


def resolve_within(candidate: str | Path, allowed: tuple[Path, ...]) -> Path:
    """Resolve `candidate` and confirm it lives under one of `allowed`.

    `Path.resolve()` follows symlinks, so a link inside an allowed directory
    pointing at /etc/shadow resolves to /etc/shadow and is refused. Checking
    the unresolved path instead is the classic way this goes wrong.
    """
    if not allowed:
        raise ToolInputError(
            "no allowed paths are configured; set KAI_TOOLS_ALLOWED_PATHS"
        )

    resolved = Path(candidate).expanduser().resolve()

    for root in allowed:
        if resolved == root or root in resolved.parents:
            return resolved

    raise ToolInputError(
        f"path is outside the allowed directories: {resolved}. "
        f"Allowed: {', '.join(str(root) for root in allowed)}"
    )
