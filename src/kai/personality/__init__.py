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
    CHALLENGE_GUIDANCE,
    CHANGED_BY,
    FAINT,
    FORMALITY_GUIDANCE,
    HUMOUR_GUIDANCE,
    INVARIANTS,
    LANGUAGE_NAMES,
    LAYER_OF,
    NO_MIXING,
    PROACTIVITY_GUIDANCE,
    VERBOSITY_GUIDANCE,
    Challenge,
    Formality,
    Humour,
    Layer,
    PersonaPrompt,
    Proactivity,
    Profile,
    Trait,
    Verbosity,
)
from kai.personality.mood import FRESH_FOR, Mood

__all__ = [
    "Mood",
    "FRESH_FOR",
    "Personality",
    "Profile",
    "Trait",
    "Layer",
    "LAYER_OF",
    "CHANGED_BY",
    "Challenge",
    "Formality",
    "Humour",
    "Proactivity",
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
        self._persona: PersonaPrompt | None = None

    # -- persona packages -------------------------------------------------

    @property
    def persona(self) -> PersonaPrompt | None:
        """The active persona package's prompt, or None while Kai is herself."""
        return self._persona

    def use_persona(self, persona: PersonaPrompt | None) -> None:
        """Speak as `persona` from the next turn; None is Kai's own profile.

        The profile is untouched. A persona is worn over it, not written into
        it, so switching back is exactly the Kai that was there before.
        """
        self._persona = persona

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
                # identity
                name=str(raw.get("name", default.name)),
                role=str(raw.get("role", default.role)),
                purpose=str(raw.get("purpose", default.purpose)),
                values=tuple(raw.get("values", default.values)),
                relationship=str(raw.get("relationship", default.relationship)),
                # character. `Profile.__post_init__` takes the mapping the file
                # now writes, the list every caller wrote before strengths
                # existed, or `Trait` objects - so an older file still parses
                # and still renders the same.
                traits=raw.get("traits", default.traits),
                # conduct
                formality=Formality(raw.get("formality", default.formality)),
                humour=Humour(raw.get("humour", default.humour)),
                verbosity=Verbosity(raw.get("verbosity", default.verbosity)),
                proactivity=Proactivity(raw.get("proactivity", default.proactivity)),
                challenge=Challenge(raw.get("challenge", default.challenge)),
                languages=tuple(raw.get("languages", default.languages)),
                custom_instructions=str(
                    raw.get("custom_instructions", default.custom_instructions)
                ),
            )
        except (TypeError, ValueError) as exc:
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
            "# Identity - who Kai is. Changed by a person editing it.",
            f"name = {_quote(profile.name)}",
            f"role = {_quote(profile.role)}",
            f"purpose = {_quote(profile.purpose)}",
            "values = [" + ", ".join(_quote(value) for value in profile.values) + "]",
            f"relationship = {_quote(profile.relationship)}",
            "",
            "# Conduct - how Kai behaves. Changed freely.",
            f"formality = {_quote(profile.formality.value)}",
            f"humour = {_quote(profile.humour.value)}",
            f"verbosity = {_quote(profile.verbosity.value)}",
            f"proactivity = {_quote(profile.proactivity.value)}",
            f"challenge = {_quote(profile.challenge.value)}",
            "languages = ["
            + ", ".join(_quote(language) for language in profile.languages)
            + "]",
            f"custom_instructions = {_quote(profile.custom_instructions)}",
            "",
            # Last, and it has to be: a TOML table ends the top-level section,
            # so any scalar written after this one would land inside `[traits]`
            # and come back as a trait named `formality`.
            "# Character - adjectives and how much of each, 0.0 to 1.0.",
            f"# Below {FAINT} a trait is kept but does not reach the model.",
            "[traits]",
        ]
        lines.extend(
            f"{_quote(trait.name)} = {trait.strength:g}" for trait in profile.traits
        )
        lines.append("")
        target.write_text("\n".join(lines), encoding="utf-8")
        self.path = target
        log.info("personality saved to %s", target)
        return target

    # -- rendering --------------------------------------------------------

    def system_prompt(self) -> str:
        """The text placed in front of the model: the persona's while one is
        active, otherwise Kai's own profile (`profile_prompt`)."""
        persona = self._persona
        if persona is None:
            return self.profile_prompt()
        language = LANGUAGE_NAMES.get(persona.language, persona.language)
        if persona.fixed:
            rule = f"Always answer in {language}, whatever language the user writes in."
        else:
            rule = (
                f"Speak {language} by default. If the user writes in another "
                "language, answer in theirs."
            )
        return "\n\n".join(
            [persona.system.strip(), rule + " " + NO_MIXING, *INVARIANTS]
        )

    def profile_prompt(self) -> str:
        """Kai's own profile, rendered - whichever persona is active.

        What the diary is written in: one objective record of the day, in her
        own voice, however many characters she wore.

        Rendered layer by layer, in the order `Layer` declares: identity, then
        character, then conduct. Not cosmetic - identity has to be read before
        the traits that colour it, or "very blunt" arrives with nothing to be
        blunt *about*.

        Every layer here is stable, which is why the whole of this string sits
        in `message[0]` and costs nothing after the first turn. Dynamic state
        is the one layer that is not rendered here; it rides in the context
        block. See `docs/personality.md`.
        """
        profile = self.profile

        # -- identity --------------------------------------------------------
        parts = [f"You are {profile.name}, {profile.role}."]
        if profile.purpose.strip():
            parts.append(profile.purpose.strip())
        if profile.values:
            parts.append("You hold to " + ", ".join(profile.values) + ".")
        if profile.relationship.strip():
            parts.append(profile.relationship.strip())

        # -- character -------------------------------------------------------
        # Only the traits above `FAINT`. A trait Kai has merely noticed is
        # stored and served but does not act - the same bargain `confirmed_at`
        # makes for preferences, for the same reason.
        acting = [trait.rendered() for trait in profile.acting_traits()]
        if acting:
            parts.append("You are " + ", ".join(acting) + ".")

        # -- conduct ---------------------------------------------------------
        parts.append(FORMALITY_GUIDANCE[profile.formality])
        parts.append(VERBOSITY_GUIDANCE[profile.verbosity])
        parts.append(HUMOUR_GUIDANCE[profile.humour])
        parts.append(PROACTIVITY_GUIDANCE[profile.proactivity])
        parts.append(CHALLENGE_GUIDANCE[profile.challenge])

        if profile.languages:
            parts.append(
                "Answer in " + " or ".join(profile.languages) + ". " + NO_MIXING
            )
        else:
            parts.append(
                "Answer in whichever language the user writes in. " + NO_MIXING
            )

        if profile.custom_instructions.strip():
            parts.append(profile.custom_instructions.strip())

        # Last, so they are the most recent thing the model read, and stated
        # as rules rather than preferences.
        parts.extend(INVARIANTS)
        return "\n\n".join(parts)
