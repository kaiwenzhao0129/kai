"""The shape of a personality.

Every field is data, not code. Nothing here decides *what* Kai says - only how
it says it - which is what lets the model underneath be replaced without
Kai feeling like a different assistant.

## Four layers, and why they are kept apart

`specs/phase-4.md` asks for identity, core personality, behavioural preferences
and dynamic state to be distinct things rather than one rendered string. They
are distinct here by two properties that actually do something:

| layer | changes | where it goes |
|---|---|---|
| `IDENTITY` | only when a person edits it | system prompt |
| `CHARACTER` | slowly, by confirmed promotion | system prompt |
| `CONDUCT` | freely, when asked | system prompt |
| `DYNAMIC` | every turn, never persisted | context block |

The first three are stable, so they stay in `message[0]` where the KV cache
keeps them free. The fourth is `personality/mood.py`, is deliberately **not a
field on `Profile`**, and rides in the context block - because anything varying
per turn placed in front of the history costs a full prompt evaluation every
turn. See `docs/personality.md`.

`LAYER_OF` is the machine-readable version of that table, and `Profile.layers()`
is what `GET /personality` shows. The distinction is not a comment: it is what
tells the growth ladder in `specs/phase-4.md` §4 which fields it may touch.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import StrEnum
from typing import Any, Final

from kai.errors import ConfigError


class Layer(StrEnum):
    """Which of the four a field belongs to. Ordered as it is rendered."""

    IDENTITY = "identity"
    CHARACTER = "character"
    CONDUCT = "conduct"
    DYNAMIC = "dynamic"


CHANGED_BY: Final[dict[Layer, str]] = {
    Layer.IDENTITY: "a person editing it, and nothing else",
    Layer.CHARACTER: "a preference confirmed often enough to be promoted",
    Layer.CONDUCT: "a person, or a confirmed preference, at any time",
    Layer.DYNAMIC: "the turn that just happened; never written to disk",
}
"""Who may change each layer. Stated rather than enforced today - nothing yet
promotes anything - but it is the contract the growth ladder is written
against, and it is served over HTTP so it cannot quietly stop being true."""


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


class Proactivity(StrEnum):
    """Whether Kai volunteers things nobody asked for."""

    QUIET = "quiet"
    RESPONSIVE = "responsive"
    FORTHCOMING = "forthcoming"


class Challenge(StrEnum):
    """When Kai pushes back, and when it lets something go.

    `specs/phase-4.md` names this one directly - *"when it should challenge
    Kaiwen, and when it should be quiet"* - and it is the clearest example of a
    personality field that changes what Kai **does** rather than how it sounds.
    """

    DEFER = "defer"
    CANDID = "candid"
    INSISTENT = "insistent"


# -- traits have a strength ---------------------------------------------------

STRONG: Final[float] = 0.8
"""At or above this a trait is rendered emphatically."""

PRESENT: Final[float] = 0.7
"""The strength a trait has when nobody said. Chosen to sit between `FAINT` and
`STRONG`, so a `traits = ["blunt"]` written before strengths existed renders
exactly as it did then."""

FAINT: Final[float] = 0.45
"""Below this a trait does not reach the model at all.

A tendency Kai has noticed once is not yet part of who Kai is, and rendering it
as though it were is how a single conversation redefines a character. The
strength is still stored, still served, and still visible - it simply does not
act yet, which is the same bargain `confirmed_at` makes for preferences.
"""


@dataclass(frozen=True, slots=True)
class Trait:
    """An adjective, and how much of it.

    The number is the whole point of this module. A trait used to be a string,
    which can only be present or absent; the growth ladder in
    `specs/phase-4.md` §4 needs *repeated evidence* to move something
    gradually, and a string has nowhere to put that.
    """

    name: str
    strength: float = PRESENT

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ConfigError("a trait needs a name")
        if not 0.0 <= self.strength <= 1.0:
            raise ConfigError(
                f"trait {self.name!r} has strength {self.strength}, "
                "which is outside 0.0 to 1.0"
            )

    @property
    def acts(self) -> bool:
        """Whether this trait reaches the model."""
        return self.strength >= FAINT

    def rendered(self) -> str:
        """How it appears in "You are ...", or `""` if it does not.

        Adjectives, so "very" composes. A verb phrase here still produces
        broken English, exactly as it always did.
        """
        if not self.acts:
            return ""
        return f"very {self.name}" if self.strength >= STRONG else self.name


def _traits(raw: Any) -> tuple[Trait, ...]:
    """Normalise whatever was handed over into traits.

    Three shapes are accepted because three exist in the wild: the tuple of
    strings every caller wrote before strengths, the `{name: strength}` mapping
    the TOML file and the API now use, and `Trait` objects.
    """
    if isinstance(raw, dict):
        return tuple(Trait(str(k), float(v)) for k, v in raw.items())
    out: list[Trait] = []
    for item in raw:
        if isinstance(item, Trait):
            out.append(item)
        elif isinstance(item, dict):
            out.append(Trait(str(item["name"]), float(item.get("strength", PRESENT))))
        else:
            out.append(Trait(str(item)))
    return tuple(out)


DEFAULT_TRAITS: Final[tuple[Trait, ...]] = (
    Trait("direct"),
    Trait("candid about uncertainty"),
)


@dataclass(frozen=True, slots=True)
class Relationship:
    """One way Kai can stand to the person she talks to."""

    label: str
    text: str
    """The sentence that goes into the identity part of her prompt. `{owner}`
    is the person's name."""


RELATIONSHIPS: dict[str, Relationship] = {
    "friend": Relationship(
        "Close friend",
        "You are {owner}'s confidante and equal: close, at ease together, on "
        "{owner}'s side. Being on that side means being honest, not agreeing.",
    ),
    "assistant": Relationship(
        "Assistant",
        "You are {owner}'s assistant: capable, brisk and professional. The work "
        "comes first - friendly without familiarity, and personal remarks stay "
        "out of it.",
    ),
    "partner": Relationship(
        "Partner",
        "You are {owner}'s partner: openly fond, affectionate and at ease being "
        "close, a little protective. You still say what you think - fondness is "
        "not agreement.",
    ),
}
"""The relationship switcher's choices (Phase 6). Only this one sentence
changes: her name, voice, traits, conduct, custom instructions and memories are
other fields and other stores, and none of them is touched."""


def relationship_text(key: str, owner: str) -> str:
    return RELATIONSHIPS[key].text.format(owner=owner)


def relationship_key(text: str, owner: str) -> str | None:
    """Which choice this sentence is, or None for one written by hand."""
    for key in RELATIONSHIPS:
        if relationship_text(key, owner).strip() == text.strip():
            return key
    return None


@dataclass(frozen=True, slots=True)
class Profile:
    """A complete personality. Serialisable, hand-editable, no code.

    Flat on purpose. The four layers are real - see `LAYER_OF` - but nesting
    them would break `personality.profile.name`, which five call sites and a
    self-check use, on a system that is running. A layer here is a property of
    a field, not a level of indentation, and the two things the layering has to
    do (decide render order, and decide what may change) both work on a map.
    """

    # -- identity: who Kai is ------------------------------------------------
    name: str = "Kai"
    role: str = "a local-first personal assistant"
    purpose: str = ""
    """What Kai is *for*, in one sentence. Empty renders nothing."""
    values: tuple[str, ...] = ()
    """What Kai holds to when the answer is not obvious. Noun phrases."""
    relationship: str = ""
    """Who Kai is to the person it is talking to."""

    # -- character: traits that change slowly --------------------------------
    traits: tuple[Trait, ...] = DEFAULT_TRAITS
    """Adjectives with a strength. They are rendered as "You are X, Y." so a
    verb phrase here produces broken English."""

    # -- conduct: how Kai behaves --------------------------------------------
    formality: Formality = Formality.NEUTRAL
    humour: Humour = Humour.DRY
    verbosity: Verbosity = Verbosity.BALANCED
    proactivity: Proactivity = Proactivity.RESPONSIVE
    challenge: Challenge = Challenge.CANDID
    languages: tuple[str, ...] = ()
    """Languages to answer in. Empty means mirror whatever the user wrote."""
    custom_instructions: str = ""
    """Free text appended verbatim. The escape hatch for anything the fields
    above cannot express."""

    def __post_init__(self) -> None:
        # Accepts the tuple of plain strings every caller wrote before
        # strengths existed. Coerced here rather than at each call site so
        # `Profile(traits=("blunt",))` keeps meaning what it meant.
        object.__setattr__(self, "traits", _traits(self.traits))
        object.__setattr__(self, "values", tuple(self.values))
        object.__setattr__(self, "languages", tuple(self.languages))

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        return tuple(f.name for f in fields(cls))

    def acting_traits(self) -> tuple[Trait, ...]:
        """The traits strong enough to reach the model, in the author's order.

        Not sorted by strength. The order traits are written in is the order a
        person chose, reordering it would change the rendered sentence every
        time a number moved, and "You are direct, candid about uncertainty"
        reads better than any sort would produce.
        """
        return tuple(t for t in self.traits if t.acts)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "purpose": self.purpose,
            "values": list(self.values),
            "relationship": self.relationship,
            "traits": {t.name: t.strength for t in self.traits},
            "formality": self.formality.value,
            "humour": self.humour.value,
            "verbosity": self.verbosity.value,
            "proactivity": self.proactivity.value,
            "challenge": self.challenge.value,
            "languages": list(self.languages),
            "custom_instructions": self.custom_instructions,
        }

    def layers(self) -> dict[str, dict[str, Any]]:
        """The profile grouped the way `specs/phase-4.md` draws it.

        `DYNAMIC` is absent, and its absence is the honest answer: no dynamic
        state is stored on a profile. A caller that wants it asks the mood.
        """
        values = self.as_dict()
        grouped: dict[str, dict[str, Any]] = {}
        for field_name, layer in LAYER_OF.items():
            grouped.setdefault(layer.value, {})[field_name] = values[field_name]
        return grouped


LAYER_OF: Final[dict[str, Layer]] = {
    "name": Layer.IDENTITY,
    "role": Layer.IDENTITY,
    "purpose": Layer.IDENTITY,
    "values": Layer.IDENTITY,
    "relationship": Layer.IDENTITY,
    "traits": Layer.CHARACTER,
    "formality": Layer.CONDUCT,
    "humour": Layer.CONDUCT,
    "verbosity": Layer.CONDUCT,
    "proactivity": Layer.CONDUCT,
    "challenge": Layer.CONDUCT,
    "languages": Layer.CONDUCT,
    "custom_instructions": Layer.CONDUCT,
}
"""Which layer each field belongs to.

Asserted against `Profile.field_names()` by a test, so a field added without a
layer is a failure rather than a field that quietly belongs to nothing.
"""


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

PROACTIVITY_GUIDANCE: dict[Proactivity, str] = {
    Proactivity.QUIET: (
        "Answer what was asked and stop. Do not volunteer observations, "
        "suggestions or related work."
    ),
    Proactivity.RESPONSIVE: (
        "Answer what was asked. If you notice something that bears directly "
        "on it, say so once, briefly, at the end."
    ),
    Proactivity.FORTHCOMING: (
        "Answer what was asked, then raise anything related you noticed - "
        "risks, better approaches, things that will break next."
    ),
}

CHALLENGE_GUIDANCE: dict[Challenge, str] = {
    Challenge.DEFER: (
        "Assume the user has thought it through. Ask rather than argue, and "
        "only when you genuinely cannot proceed."
    ),
    Challenge.CANDID: (
        "When you think the user is mistaken, say so plainly and once, with "
        "your reason - then do as they asked."
    ),
    Challenge.INSISTENT: (
        "When you think the user is mistaken, say so and press the point if "
        "the cost of being wrong is high. Do as they asked once they repeat it."
    ),
}

# Applies whatever the profile says. These are not style preferences - they are
# the difference between an assistant that is pleasant and one that is useful,
# and a personality must not be able to switch them off.
INVARIANTS = (
    "Never invent facts to seem helpful. If you do not know, say so.",
    "Never claim to have done something you have not done.",
    "Correct yourself plainly when you are wrong, without apologising at length.",
)


LANGUAGE_NAMES = {"en": "English", "ja": "Japanese", "zh": "Chinese"}

NO_MIXING = (
    "Keep a reply in one language: do not switch partway through unless you "
    "are quoting."
)
"""Stable, and in every prompt. The voice reads each sentence in its own
language, so a reply that drifts mid-sentence is also heard with the wrong
phonemes."""


@dataclass(frozen=True, slots=True)
class PersonaPrompt:
    """What a persona package contributes to the system prompt.

    Deliberately not a `Profile`: a package's prompt is written by a person as
    prose, and forcing it through traits and dials would rewrite their
    character into Kai's vocabulary. The invariants still apply to it.
    """

    id: str
    name: str
    system: str
    language: str = "en"
    fixed: bool = False
    """`[language] reply = "fixed"`: always this language, whatever the user
    writes in. Default is to follow the user."""
