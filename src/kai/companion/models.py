"""The two vocabularies, and the line between them.

`specs/phase-4.md` §7 asks for the companion controller to be designed *before*
any 3D, because it is the decision that lets the LLM, the character model, the
renderer and the animation system each be replaced without rebuilding Kai's
brain.

That decision comes down to which words live on which side of one line:

    Intent        what Kai decided        feeling, attention, activity
      │
      ▼           the controller, and nothing else, knows both
    Pose          what a renderer draws   emotion, expression, gaze

An intent says **look at the person I am talking to**. A pose says
`yaw = 0.0, pitch = 0.05`. The brain must never write the second, because those
are a renderer's coordinates and writing them would tie Kai's mind to one body;
a renderer must never guess the first, because "the person" is not a fact a
blendshape knows.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final


class Attention(StrEnum):
    """Where Kai is looking, named rather than measured.

    The smallest piece of `specs/phase-4.md` §10 - "Kai's house", the computer
    environment as logical locations a companion understands. These are the
    locations that exist today; a second monitor and a physical device are
    listed there and are not here, because nothing can currently tell Kai it is
    at one.
    """

    AHEAD = "ahead"
    """Nothing in particular. The resting pose, not an absence of one."""

    USER = "user"
    """The person Kai is talking to."""

    SCREEN = "screen"
    """What is being worked on."""

    SELF = "self"
    """Inward. Kai working on its own business - a scheduled task, a nightly
    pass - rather than on anything a person just said."""

    AWAY = "away"
    """Disengaged, and deliberately not the same as `AHEAD`. Looking straight
    ahead at rest reads as attentive; looking off reads as not listening, and a
    companion needs both."""


@dataclass(frozen=True, slots=True)
class Intent:
    """What Kai decided. No coordinates, no blendshapes, no renderer.

    Every field has something that actually produces it, which is the bar this
    module had to clear to be worth existing: `feeling` comes from the mood
    marker the model emits, `activity` from the voice loop and the turn path,
    and `attention` from whether the turn belongs to a person or to Kai's own
    business.
    """

    feeling: str = "neutral"
    """How Kai feels. Mostly VRM's vocabulary, and since 2026-09-17 not only it.

    `backend/mood.py` measured the marker format against the live model and
    `backend/device.py` argues for the presets: a model downloaded from anywhere
    already speaks them. The map to `expression` was the identity for as long as
    the two sets matched.

    They no longer do. `confused` and `excited` were added to `EMOTIONS` on
    measured evidence and VRM has neither, so `VRM_PRESET` below translates
    those two and passes everything else through. This is the line doing its
    job rather than a crack in it: the brain gained a word without learning what
    a blendshape is.
    """

    activity: str = "idle"
    attention: Attention = Attention.AHEAD


@dataclass(frozen=True, slots=True)
class Pose:
    """What a renderer draws. An avatar, an LED ring, a servo, a web page."""

    emotion: str
    expression: str
    """A VRM expression preset. *Not* the same thing as the emotion.

    An emotion is what Kai feels and changes slowly; an expression is what the
    face is doing this instant and depends on what Kai is busy with. Neutral
    while thinking should not look identical to neutral while idle, and
    deciding that belongs to neither end of the line - the brain does not know
    what a blendshape is, and the renderer does not know that Kai is thinking
    about something on the user's behalf.
    """

    yaw: float
    pitch: float
    activity: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "emotion": self.emotion,
            "expression": self.expression,
            "gaze": {"yaw": self.yaw, "pitch": self.pitch},
            "activity": self.activity,
        }


# -- the tables the controller owns -------------------------------------------

GAZE: Final[dict[Attention, tuple[float, float]]] = {
    # Radians, left-negative and down-negative, matching `device.py`.
    Attention.AHEAD: (0.0, 0.0),
    # Very slightly up. Level with a camera reads as staring through somebody;
    # a few degrees above reads as looking at them.
    Attention.USER: (0.0, 0.05),
    Attention.SCREEN: (0.0, -0.25),
    Attention.SELF: (-0.15, -0.10),
    Attention.AWAY: (0.55, 0.0),
}

THINKING_EXPRESSION: Final[str] = "lookUp"
"""What a face does while working something out.

A convention rather than a measurement, and conventional for a reason: a face
that holds a smile through eight seconds of silence reads as frozen, and a face
that looks up reads as thinking. It belongs here because neither end owns it -
`lookUp` is a blendshape the brain has never heard of, and "is thinking" is a
state the renderer is not told the meaning of.
"""

NEUTRAL: Final[str] = "neutral"

VRM_PRESET: Final[dict[str, str]] = {
    # `confused` has no VRM preset, and none of them is close. `surprised` is
    # wide-eyed and open-mouthed, which is nearly the opposite of a puzzled
    # face; `angry` furrows the brows and reads hostile. So a VRM avatar shows
    # neutral and is not lied to, while a renderer that speaks the richer
    # vocabulary - `backend/companion_page.py` does - draws the real thing from
    # `emotion`. Picking a wrong preset would look like an answer and be a
    # misrepresentation.
    "confused": NEUTRAL,
    # `excited` is a shade of happy rather than a different thing, so the
    # nearest preset is genuinely near.
    "excited": "happy",
    # Softer than their presets, which the 3D face renders at partial weight;
    # a preset-only renderer shows the nearest whole one.
    "annoyed": "angry",
    "concerned": "sad",
}
"""Feelings that are not VRM presets, and the preset a VRM renderer should use.

Empty until 2026-09-17, when `device.EMOTIONS` gained two words the format does
not have. This dictionary is the whole cost of that, and the reason
`Pose.expression` was kept separate from `Intent.feeling` in the first place:
the brain says how Kai feels, the controller says what a face should do about
it, and neither had to learn the other's vocabulary to gain a word.
"""
