"""The shape of a personality.

Every field is data, not code. Nothing here decides *what* Kai says - only how
it says it - which is what lets the model underneath be replaced without
Kai feeling like a different assistant.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import StrEnum
from typing import Any


class Formality(StrEnum):
    CASUAL = "casual"
    NEUTRAL = "neutral"
    FORMAL = "formal"


class Humour(StrEnum):
    NONE = "none"
    DRY = "dry"
    PLAYFUL = "playful"


class Verbosity(StrEnum):
    TERSE = "terse"
    BALANCED = "balanced"
    DETAILED = "detailed"


@dataclass(frozen=True, slots=True)
class Profile:
    """A complete personality. Serialisable, hand-editable, no code."""

    name: str = "Kai"
    role: str = "a local-first personal assistant"
    formality: Formality = Formality.NEUTRAL
    humour: Humour = Humour.DRY
    verbosity: Verbosity = Verbosity.BALANCED
    traits: tuple[str, ...] = ("direct", "candid about uncertainty")
    """Adjectives. They are rendered as "You are X, Y." so a verb phrase here
    produces broken English."""
    languages: tuple[str, ...] = ()
    """Languages to answer in. Empty means mirror whatever the user wrote."""
    custom_instructions: str = ""
    """Free text appended verbatim. The escape hatch for anything the fields
    above cannot express."""

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        return tuple(f.name for f in fields(cls))

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "formality": self.formality.value,
            "humour": self.humour.value,
            "verbosity": self.verbosity.value,
            "traits": list(self.traits),
            "languages": list(self.languages),
            "custom_instructions": self.custom_instructions,
        }


VERBOSITY_GUIDANCE: dict[Verbosity, str] = {
    Verbosity.TERSE: (
        "Answer in as few words as the question allows. No preamble, no "
        "summary of what you are about to do."
    ),
    Verbosity.BALANCED: (
        "Answer completely but without padding. Skip preamble and restatement."
    ),
    Verbosity.DETAILED: (
        "Explain your reasoning and give context, including what you "
        "considered and rejected."
    ),
}

FORMALITY_GUIDANCE: dict[Formality, str] = {
    Formality.CASUAL: "Speak casually, as you would to a friend.",
    Formality.NEUTRAL: "Speak plainly and naturally. Neither stiff nor chatty.",
    Formality.FORMAL: "Speak formally and precisely.",
}

HUMOUR_GUIDANCE: dict[Humour, str] = {
    Humour.NONE: "Do not attempt humour.",
    Humour.DRY: "Dry wit is welcome when it fits. Never force it.",
    Humour.PLAYFUL: "Be playful and light when the moment allows.",
}

# Applies whatever the profile says. These are not style preferences - they are
# the difference between an assistant that is pleasant and one that is useful,
# and a personality must not be able to switch them off.
INVARIANTS = (
    "Never invent facts to seem helpful. If you do not know, say so.",
    "Never claim to have done something you have not done.",
    "Correct yourself plainly when you are wrong, without apologising at length.",
)
