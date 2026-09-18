"""The companion controller - intent in, pose out.

**This module must not contain** reasoning, memory, tools, network calls or any
knowledge of how a pose is displayed. It is a pure function from what Kai
decided to what a body should do, and that purity is the whole feature:

    controller.pose(intent)  ->  Pose

`specs/phase-4.md` §7 says to build this *before* any 3D, and gives the reason:

> This is the decision that lets the LLM, the character model, the renderer and
> the animation system each be replaced without rebuilding Kai's brain - so it
> is worth designing slowly and is the first thing to get right in this half of
> the plan.

## What it is for, concretely

Before this, the brain wrote `emotion` straight onto the device bus and a
renderer read it. That works for one field and does not extend: the moment Kai
needs to *look at something*, the brain would be writing radians - a renderer's
coordinates - and Kai's mind would be tied to one body.

So there is a line, and exactly one thing crosses it. See `models.py`.

## Why it is a module and not part of the backend

`backend/device.py` is in the backend because it is ephemeral fan-out with no
domain logic in it. This has domain logic and no state at all: it is where the
decisions live about what a companion *does* with what it feels. It imports
nothing from Kai but its own models, which is what lets it be tested without a
backend, a model, or a renderer.

Specification: `specs/35-companion-controller.md`
"""

from __future__ import annotations

from kai.companion.models import (
    GAZE,
    NEUTRAL,
    THINKING_EXPRESSION,
    VRM_PRESET,
    Attention,
    Intent,
    Pose,
)
from kai.logging import get_logger

__all__ = [
    "Attention",
    "Controller",
    "Intent",
    "Pose",
    "NAME",
    "SPEC",
]

NAME = "companion"
SPEC = "specs/35-companion-controller.md"

log = get_logger(__name__)


class Controller:
    """Turns intent into a pose. Holds nothing, decides everything.

    Stateless on purpose. A controller that remembered the last pose would be a
    second place the current state lives, and there is already one - the device
    bus. Two would disagree, and a companion whose parts disagree reads as a box
    of parts, which is the failure `backend/device.py` exists to prevent.
    """

    def pose(self, intent: Intent) -> Pose:
        """The whole of it."""
        yaw, pitch = GAZE[intent.attention]
        return Pose(
            emotion=intent.feeling,
            expression=self.expression(intent),
            yaw=yaw,
            pitch=pitch,
            activity=intent.activity,
        )

    def expression(self, intent: Intent) -> str:
        """What the face is doing this instant.

        The one composition neither end can make. `thinking` overrides a
        *neutral* feeling and not a felt one: a face that holds a smile through
        eight seconds of silence reads as frozen, and a face that looks up
        reads as working something out - but a Kai that is thinking *and*
        pleased should look pleased, because the feeling is the rarer signal
        and the one a person actually reads.
        """
        if intent.activity == "thinking" and intent.feeling == NEUTRAL:
            return THINKING_EXPRESSION
        return VRM_PRESET.get(intent.feeling, intent.feeling)
