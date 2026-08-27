"""Bringing a skill's code into the process, for the ones a human named.

## The distinction the whole module rests on

`manifest.discover` reads TOML. This imports Python. The first is safe against
a directory anybody can write to; the second is not, and no amount of validation
makes it so — a skill's code runs at import time, before anything can inspect it.

So the gate is not cleverness, it is a name in configuration. `KAI_SKILLS` lists
what may load, exactly as `KAI_TOOLS_DANGEROUS` lists which destructive tools may
run. A skill that is present and valid and unlisted is visible and inert.

## What loading checks, and what it cannot

**Checks:** the manifest parses, required imports resolve, required settings have
values, the module exposes the contract, and — the useful one — no tool it
contributes exceeds the permission the manifest declared.

**Cannot check:** anything about what the code does once it is running. A loaded
skill is in-process and trusted. It can read the filesystem, open sockets, and
reach into Kai's own objects, and nothing here stops it. That is not a gap to be
closed later by this module; it is the reason loading requires a person.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from kai.errors import SkillLoadError
from kai.logging import get_logger
from kai.skills.manifest import Manifest
from kai.tools import Permission

log = get_logger(__name__)

ORDER = {Permission.READ: 0, Permission.WRITE: 1, Permission.DANGEROUS: 2}


@dataclass(frozen=True, slots=True)
class Loaded:
    """A skill that is in the process and working."""

    manifest: Manifest
    tools: tuple[Any, ...] = ()
    actions: tuple[tuple[str, Any], ...] = ()

    @property
    def name(self) -> str:
        return self.manifest.name


def load(manifest: Manifest, settings: dict[str, str] | None = None) -> Loaded:
    """Import a skill and collect what it contributes.

    Raises `SkillLoadError` for every failure, including one raised by the
    skill's own import. A skill that explodes on import must look like a skill
    that failed to load, not like Kai crashing.
    """
    missing = manifest.missing_requirements()
    if missing:
        raise SkillLoadError(
            f"{manifest.name}: needs {', '.join(missing)}, which "
            f"{'is' if len(missing) == 1 else 'are'} not installed. Kai does "
            "not install packages; install them yourself and restart."
        )

    absent = manifest.missing_settings(settings or {})
    if absent:
        keys = ", ".join(
            f"KAI_SKILL_{manifest.name.upper()}_{s.upper()}" for s in absent
        )
        raise SkillLoadError(f"{manifest.name}: needs configuring. Set {keys}.")

    module = _import(manifest)
    tools = tuple(_call(module, "tools", manifest, settings or {}))
    actions = tuple(_call(module, "actions", manifest, settings or {}))

    _check_ceiling(manifest, tools)
    log.info(
        "skill %s v%s loaded: %d tool(s), %d action(s)",
        manifest.name,
        manifest.version,
        len(tools),
        len(actions),
    )
    return Loaded(manifest=manifest, tools=tools, actions=tuple(actions))


def _import(manifest: Manifest) -> ModuleType:
    """Import the skill package from its directory, under its own name."""
    entry = manifest.path / "__init__.py"
    if not entry.is_file():
        raise SkillLoadError(f"{manifest.name}: no __init__.py")

    module_name = f"kai_skill_{manifest.name}"
    spec = importlib.util.spec_from_file_location(module_name, entry)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise SkillLoadError(f"{manifest.name}: could not be imported")

    module = importlib.util.module_from_spec(spec)
    # Registered before execution so a skill split across several files can
    # import its own siblings. Removed again on failure, so a half-initialised
    # module is never left behind for the next attempt to find.
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(module_name, None)
        raise SkillLoadError(f"{manifest.name}: failed to import: {exc}") from exc
    return module


def _call(module: ModuleType, hook: str, manifest: Manifest, settings: dict) -> list:
    """Call an optional `tools()` or `actions()` hook.

    Both are optional: a skill contributing only actions should not have to
    write an empty `tools()`.
    """
    function = getattr(module, hook, None)
    if function is None:
        return []
    try:
        produced = function(settings)
    except Exception as exc:
        raise SkillLoadError(f"{manifest.name}: {hook}() raised: {exc}") from exc
    return list(produced or [])


def _check_ceiling(manifest: Manifest, tools: tuple[Any, ...]) -> None:
    """Refuse a skill whose tools exceed the permission it declared.

    The one lie worth catching. A manifest is how a person decides whether to
    enable something, so a skill describing itself as read-only and shipping a
    tool that deletes has misled the only human in the loop.

    This verifies the *declaration*, not the behaviour: a tool marked READ that
    quietly writes is not detectable here, and the tool manager cannot see it
    either. That is stated in docs/skills.md rather than implied away.
    """
    ceiling = ORDER[manifest.max_permission]
    for tool in tools:
        permission = getattr(tool, "permission", None)
        if permission is None:
            raise SkillLoadError(
                f"{manifest.name}: {getattr(tool, 'name', tool)!r} declares no "
                "permission"
            )
        if ORDER.get(permission, 99) > ceiling:
            raise SkillLoadError(
                f"{manifest.name}: declares max_permission="
                f"{manifest.max_permission.value!r} but tool "
                f"{getattr(tool, 'name', '?')!r} is {permission.value!r}. "
                "Refusing to load a skill that understates what it does."
            )
