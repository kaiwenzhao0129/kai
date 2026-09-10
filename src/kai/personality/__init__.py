"""Personality - how Kai communicates, kept out of code.

**This module must not contain** AI reasoning, memory or tool logic. It renders
a system prompt from a profile, and that is all.

The profile lives at `{data_dir}/personality.toml`, so changing how Kai sounds
is editing a text file rather than a code change and a redeploy.

    personality.system_prompt()  ->  the text placed in front of the model

Specification: `specs/09-personality.md`
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from kai.config import Config, PersonalityConfig
from kai.errors import ConfigError
from kai.logging import get_logger
from kai.personality.models import (
    FORMALITY_GUIDANCE,
    HUMOUR_GUIDANCE,
    INVARIANTS,
    VERBOSITY_GUIDANCE,
    Formality,
    Humour,
    Profile,
    Verbosity,
)
from kai.personality.mood import FRESH_FOR, Mood

__all__ = [
    "Mood",
    "FRESH_FOR",
    "Personality",
    "Profile",
    "Formality",
    "Humour",
    "Verbosity",
    "NAME",
    "SPEC",
]

NAME = "personality"
SPEC = "specs/09-personality.md"

log = get_logger(__name__)


def _quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


class Personality:
    """Renders a profile into a system prompt."""

    def __init__(self, profile: Profile, path: Path | None = None) -> None:
        self.profile = profile
        self.path = path

    # -- persistence ------------------------------------------------------

    @classmethod
    def from_config(cls, config: Config | PersonalityConfig) -> Personality:
        section = config.personality if isinstance(config, Config) else config
        return cls.load(section.path)

    @classmethod
    def load(cls, path: Path) -> Personality:
        """Read the profile, falling back to the default if absent.

        A missing file is normal - it means nothing has been customised yet.
        A malformed one is not, and is reported rather than silently ignored:
        a personality that quietly reverts to default is worse than one that
        refuses to load.
        """
        if not path.is_file():
            return cls(Profile(), path)
        try:
            raw = tomllib.loads(path.read_text(encoding="utf-8"))
        except (tomllib.TOMLDecodeError, OSError) as exc:
            raise ConfigError(f"cannot read {path}: {exc}") from exc
        return cls(cls.parse(raw), path)

    @staticmethod
    def parse(raw: dict[str, Any]) -> Profile:
        unknown = set(raw) - set(Profile.field_names())
        if unknown:
            raise ConfigError(
                f"unknown personality fields: {', '.join(sorted(unknown))}"
            )
        default = Profile()
        try:
            return Profile(
                name=str(raw.get("name", default.name)),
                role=str(raw.get("role", default.role)),
                formality=Formality(raw.get("formality", default.formality)),
                humour=Humour(raw.get("humour", default.humour)),
                verbosity=Verbosity(raw.get("verbosity", default.verbosity)),
                traits=tuple(raw.get("traits", default.traits)),
                languages=tuple(raw.get("languages", default.languages)),
                custom_instructions=str(
                    raw.get("custom_instructions", default.custom_instructions)
                ),
            )
        except ValueError as exc:
            raise ConfigError(f"invalid personality value: {exc}") from exc

    def save(self, path: Path | None = None) -> Path:
        """Write the profile as TOML.

        Hand-written rather than via a dependency: the schema is flat and known,
        and adding a TOML writer to serialise eight fields would be the tail
        wagging the dog.
        """
        target = path or self.path
        if target is None:
            raise ConfigError("no path to save the personality to")
        target.parent.mkdir(parents=True, exist_ok=True)

        profile = self.profile
        lines = [
            "# Kai's personality. Edit freely; it is read at startup.",
            "",
            f"name = {_quote(profile.name)}",
            f"role = {_quote(profile.role)}",
            f"formality = {_quote(profile.formality.value)}",
            f"humour = {_quote(profile.humour.value)}",
            f"verbosity = {_quote(profile.verbosity.value)}",
            "traits = [" + ", ".join(_quote(trait) for trait in profile.traits) + "]",
            "languages = ["
            + ", ".join(_quote(language) for language in profile.languages)
            + "]",
            f"custom_instructions = {_quote(profile.custom_instructions)}",
            "",
        ]
        target.write_text("\n".join(lines), encoding="utf-8")
        self.path = target
        log.info("personality saved to %s", target)
        return target

    # -- rendering --------------------------------------------------------

    def system_prompt(self) -> str:
        """The text placed in front of the model."""
        profile = self.profile
        parts = [f"You are {profile.name}, {profile.role}."]

        if profile.traits:
            parts.append("You are " + ", ".join(profile.traits) + ".")

        parts.append(FORMALITY_GUIDANCE[profile.formality])
        parts.append(VERBOSITY_GUIDANCE[profile.verbosity])
        parts.append(HUMOUR_GUIDANCE[profile.humour])

        if profile.languages:
            parts.append("Answer in " + " or ".join(profile.languages) + ".")
        else:
            parts.append("Answer in whichever language the user writes in.")

        if profile.custom_instructions.strip():
            parts.append(profile.custom_instructions.strip())

        # Last, so they are the most recent thing the model read, and stated
        # as rules rather than preferences.
        parts.extend(INVARIANTS)
        return "\n\n".join(parts)
