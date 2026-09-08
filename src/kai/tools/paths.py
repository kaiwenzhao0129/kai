"""Path confinement.

Every file tool goes through `resolve_within`. The rule it enforces is simple
and the implementation is short on purpose: `..`, symlinks and absolute paths
are all resolved *before* the check, so the decision is made about the real
destination rather than about the string the caller typed.
"""

from __future__ import annotations

from pathlib import Path

from kai.errors import ToolInputError


def _inside(path: Path, allowed: tuple[Path, ...]) -> bool:
    return any(path == root or root in path.parents for root in allowed)


def resolve_within(candidate: str | Path, allowed: tuple[Path, ...]) -> Path:
    """Resolve `candidate` and confirm it lives under one of `allowed`.

    `Path.resolve()` follows symlinks, so a link inside an allowed directory
    pointing at /etc/shadow resolves to /etc/shadow and is refused. Checking
    the unresolved path instead is the classic way this goes wrong.

    **A relative path means "inside the allowed directory", not "inside the
    server's working directory".** That is what it used to mean, and the
    consequence was that a model doing the obvious thing failed: asked to read
    a file it had just listed, it says `notes.md`, which resolved against
    `~/kai/app` and was refused for being outside. Watching that happen twice
    in one test session is what prompted this. The working directory of the
    process is an implementation detail of the deployment and is not a place
    any caller means.

    Confinement is unchanged, because the check still runs on the *resolved*
    result: `../../etc/passwd` joined to an allowed root still resolves out of
    it and is still refused. This widens what is expressible, never what is
    reachable.
    """
    if not allowed:
        raise ToolInputError(
            "no allowed paths are configured; set KAI_TOOLS_ALLOWED_PATHS"
        )

    raw = Path(candidate).expanduser()
    if raw.is_absolute():
        resolved = raw.resolve()
        if _inside(resolved, allowed):
            return resolved
        raise ToolInputError(
            f"path is outside the allowed directories: {resolved}. "
            f"Allowed: {', '.join(str(root) for root in allowed)}"
        )

    # Relative. Tried against each allowed directory in order, preferring one
    # where the file already exists so that reading back something just listed
    # finds it, and falling back to the first so that writing something new
    # lands somewhere predictable rather than nowhere.
    fallback: Path | None = None
    for root in allowed:
        attempt = (root / raw).resolve()
        if not _inside(attempt, allowed):
            continue
        if attempt.exists():
            return attempt
        if fallback is None:
            fallback = attempt
    if fallback is not None:
        return fallback

    raise ToolInputError(
        f"path is outside the allowed directories: {raw}. "
        f"Allowed: {', '.join(str(root) for root in allowed)}"
    )
