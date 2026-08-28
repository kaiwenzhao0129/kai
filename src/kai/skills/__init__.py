"""Skills - capability Kai gains without the core changing.

**This module must not contain** tools, actions, or anything a skill does. It
owns the *contract*: what a skill must declare, how one is found, when one may
be loaded, and what it contributes when it is.

## Why this exists now

Kai had three registries with the same shape - tools, task actions, model
adapters - and every new capability meant editing the core in two or three
places. A skill is the bundle: one directory contributing tools and actions
together, added or removed without touching anything else.

## Discovery and loading are different operations

Reading a manifest is safe. Importing a skill is not - its code runs at import
time, before anything can inspect it - and a skill directory is not reviewed
source the way the rest of the repository is.

So discovery is free and loading requires a name in configuration. A skill that
is present, valid and unlisted is **visible and inert**, which is the property
that makes it safe to point Kai at a directory somebody else wrote to.

    KAI_SKILLS_PATH=~/kai-skills     # where to look
    KAI_SKILLS=media,docker          # what may actually run

Specification: `specs/16-skills.md`
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass
from pathlib import Path

from kai.config import Config, SkillsConfig
from kai.errors import SkillError, SkillNotFoundError
from kai.logging import get_logger
from kai.skills import manifest as manifests
from kai.skills.loader import Loaded, load
from kai.skills.manifest import Manifest, Setting

__all__ = [
    "Skills",
    "Manifest",
    "Setting",
    "Loaded",
    "Status",
    "NAME",
    "SPEC",
]

NAME = "skills"
SPEC = "specs/16-skills.md"

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Status:
    """What Kai knows about one skill, whether or not it is running."""

    manifest: Manifest | None
    name: str
    enabled: bool
    loaded: bool
    error: str | None = None
    tools: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()

    @property
    def state(self) -> str:
        """One word, for a person scanning a list."""
        if self.error:
            return "broken"
        if self.loaded:
            return "loaded"
        return "available" if not self.enabled else "failed"


class Skills:
    """Finds skills, loads the ones that are allowed, reports on all of them."""

    def __init__(
        self,
        root: Path | None,
        enabled: frozenset[str] = frozenset(),
        settings: dict[str, dict[str, str]] | None = None,
    ) -> None:
        self._root = Path(root).expanduser() if root else None
        self._enabled = frozenset(enabled)
        self._settings = settings or {}
        self._loaded: dict[str, Loaded] = {}
        self._errors: dict[str, str] = {}
        self._found: list[Manifest] = []
        self._broken: list[str] = []

    @classmethod
    def from_config(cls, config: Config | SkillsConfig) -> Skills:
        section = config.skills if isinstance(config, Config) else config
        return cls(section.path, section.enabled, section.settings)

    # -- discovery --------------------------------------------------------

    def discover(self) -> builtins.list[Manifest]:
        """Read every manifest. Runs no skill code."""
        if self._root is None:
            return []
        self._found, self._broken = manifests.discover(self._root)
        for problem in self._broken:
            log.warning("skill directory ignored: %s", problem)
        return self._found

    # -- loading ----------------------------------------------------------

    def load_enabled(self) -> builtins.list[Loaded]:
        """Load every skill that is both present and named in configuration.

        One skill failing must not stop the others or the backend, so each is
        attempted separately and its failure recorded rather than raised. A
        broken skill you can see is far better than a Kai that will not start.
        """
        self.discover()
        by_name = {m.name: m for m in self._found}

        for name in sorted(self._enabled):
            if name in self._loaded:
                continue
            found = by_name.get(name)
            if found is None:
                self._errors[name] = "enabled but not found on the skills path"
                log.warning("skill %r is enabled but was not found", name)
                continue
            try:
                self._loaded[name] = load(found, self._settings.get(name, {}))
                self._errors.pop(name, None)
            except SkillError as exc:
                self._errors[name] = str(exc)
                log.warning("skill %r did not load: %s", name, exc)
        return list(self._loaded.values())

    # -- what they contribute ---------------------------------------------

    def tools(self) -> tuple:
        """Every tool from every loaded skill, for the tool manager.

        They go into the *same* registry as the built-ins, so they meet the same
        permission gate, the same confirmation tokens and the same audit log.
        A skill with its own execution path would be a second front door.
        """
        return tuple(tool for skill in self._loaded.values() for tool in skill.tools)

    def actions(self) -> dict:
        return {
            name: action
            for skill in self._loaded.values()
            for name, action in skill.actions
        }

    # -- reporting --------------------------------------------------------

    def get(self, name: str) -> Status:
        for status in self.list():
            if status.name == name:
                return status
        raise SkillNotFoundError(f"no skill named {name!r}")

    def list(self) -> builtins.list[Status]:
        """Everything found or configured, loaded or not."""
        by_name = {m.name: m for m in self._found}
        names = set(by_name) | set(self._enabled) | set(self._errors)

        statuses = []
        for name in sorted(names):
            running = self._loaded.get(name)
            statuses.append(
                Status(
                    manifest=by_name.get(name),
                    name=name,
                    enabled=name in self._enabled,
                    loaded=running is not None,
                    error=self._errors.get(name),
                    tools=tuple(
                        getattr(t, "name", "?")
                        for t in (running.tools if running else ())
                    ),
                    actions=tuple(n for n, _ in (running.actions if running else ())),
                )
            )
        return statuses

    @property
    def problems(self) -> builtins.list[str]:
        """Directories that could not even be read as skills."""
        return list(self._broken)
