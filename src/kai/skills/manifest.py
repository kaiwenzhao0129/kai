"""Reading what a skill claims about itself, without running any of it.

TOML rather than JSON because a manifest is written by a person and read by a
person, and `tomllib` has been in the standard library since 3.11 — so this
costs no dependency, which `docs/architecture.md` cares about.

## Everything here is a claim

A manifest is the skill describing itself. It is not evidence. `max_permission`
in particular is checked against the tools that actually turn up
(`loader.py`), because a manifest saying "this only reads" while shipping a tool
that writes is the single most useful lie to catch — and the only one this
module can catch cheaply.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from kai.errors import SkillManifestError
from kai.tools import Permission

MANIFEST_NAME = "skill.toml"

_PERMISSIONS = {p.value: p for p in Permission}


@dataclass(frozen=True, slots=True)
class Setting:
    """One thing a skill must or may be configured with."""

    name: str
    description: str = ""
    required: bool = False

    @property
    def env_key(self) -> str:
        """Where its value comes from. Never a secret in the manifest itself."""
        return self.name.upper()


@dataclass(frozen=True, slots=True)
class Manifest:
    """What a skill says it is."""

    name: str
    description: str
    version: str
    path: Path
    provides: tuple[str, ...] = ()
    """Tool and action names it expects to contribute. Documentation for a
    person deciding whether to enable it - the real list comes from loading."""

    max_permission: Permission = Permission.READ
    """The highest permission any of its tools uses. A ceiling it must not
    exceed, not a grant."""

    requires: tuple[str, ...] = ()
    """Importable module names. Kai checks these and never installs them."""

    settings: tuple[Setting, ...] = ()

    def missing_requirements(self) -> tuple[str, ...]:
        """Which declared imports are not available. Checked without importing
        the skill itself, so a missing dependency is a refusal rather than an
        ImportError from somewhere inside somebody else's code."""
        import importlib.util

        missing = []
        for module in self.requires:
            try:
                if importlib.util.find_spec(module) is None:
                    missing.append(module)
            except (ImportError, ValueError):
                missing.append(module)
        return tuple(missing)

    def missing_settings(self, values: dict[str, str]) -> tuple[str, ...]:
        return tuple(
            setting.name
            for setting in self.settings
            if setting.required and not values.get(setting.name)
        )


def read(directory: Path) -> Manifest:
    """Parse one skill directory's manifest. Imports nothing."""
    path = directory / MANIFEST_NAME
    if not path.is_file():
        raise SkillManifestError(f"{directory.name}: no {MANIFEST_NAME}")

    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
        raise SkillManifestError(
            f"{directory.name}: cannot read manifest: {exc}"
        ) from exc

    name = str(raw.get("name", "")).strip()
    if not name:
        raise SkillManifestError(f"{directory.name}: manifest has no name")
    if name != directory.name:
        # Otherwise "enable the media skill" and "the directory called media"
        # can mean two different things, which is a bad property for the only
        # gate between a directory and running its code.
        raise SkillManifestError(
            f"{directory.name}: manifest name is {name!r}; it must match "
            "the directory it lives in"
        )

    raw_permission = str(raw.get("max_permission", Permission.READ.value)).lower()
    if raw_permission not in _PERMISSIONS:
        raise SkillManifestError(
            f"{name}: max_permission is {raw_permission!r}; expected one of "
            f"{', '.join(sorted(_PERMISSIONS))}"
        )

    return Manifest(
        name=name,
        description=str(raw.get("description", "")).strip(),
        version=str(raw.get("version", "0")).strip(),
        path=directory,
        provides=tuple(str(item) for item in raw.get("provides", ())),
        max_permission=_PERMISSIONS[raw_permission],
        requires=tuple(str(item) for item in raw.get("requires", ())),
        settings=_settings(name, raw.get("settings", {})),
    )


def _settings(skill: str, raw: object) -> tuple[Setting, ...]:
    if not isinstance(raw, dict):
        raise SkillManifestError(f"{skill}: [settings] must be a table")
    parsed = []
    for key, value in raw.items():
        if not isinstance(value, dict):
            raise SkillManifestError(f"{skill}: setting {key!r} must be a table")
        parsed.append(
            Setting(
                name=str(key),
                description=str(value.get("description", "")),
                required=bool(value.get("required", False)),
            )
        )
    return tuple(parsed)


def discover(root: Path) -> tuple[list[Manifest], list[str]]:
    """Read every manifest under `root`. Returns what parsed and what did not.

    Errors are returned rather than raised: one broken skill directory must not
    make the other five invisible, and a person needs to be told which one is
    broken rather than having discovery fail as a whole.
    """
    if not root.is_dir():
        return [], []

    found, problems = [], []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        if directory.name.startswith((".", "_")):
            continue
        try:
            found.append(read(directory))
        except SkillManifestError as exc:
            problems.append(str(exc))
    return found, problems
