"""Letting Kai look at an image during a run.

Module 8 shipped an API and no tool, so a *client* could ask Kai to describe a
picture and Kai could not do it for itself. An orchestrator step that says "read
the error in this screenshot" had no way to.

READ, and that is not a formality. Describing an image changes nothing: no byte
of the file is touched, nothing is written, and the picture is dropped once
described (`kai/vision/__init__.py`). It costs a model swap, which is a
performance question rather than a permission one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from kai.errors import VisionError
from kai.tools.base import Parameter, Permission, Result
from kai.vision import Detail, Vision

DETAILS = ", ".join(d.value for d in Detail)


class DescribeImage:
    """Describe an image on disk, inside the allowed paths."""

    name = "describe_image"
    description = (
        "Look at an image file and describe what is in it. Use detail='text' to "
        "read words in a screenshot, 'brief' for one sentence, 'full' otherwise. "
        "Pass a question to ask about the image instead of getting a general "
        "description."
    )
    permission = Permission.READ
    parameters = (
        Parameter(name="path", description="Image file to look at", required=True),
        Parameter(
            name="detail",
            description=f"How much to say: {DETAILS}",
            required=False,
        ),
        Parameter(
            name="question",
            description="Ask about the image instead of describing it",
            required=False,
        ),
    )

    def __init__(self, vision: Vision, allowed: Sequence[Path]) -> None:
        self._vision = vision
        self._allowed = tuple(allowed)

    def run(self, arguments: Mapping[str, Any]) -> Result:
        raw = str(arguments.get("detail", Detail.FULL.value)).strip().lower()
        try:
            detail = Detail(raw)
        except ValueError:
            return Result(
                tool=self.name,
                ok=False,
                output=f"detail must be one of {DETAILS}, got {raw!r}",
            )

        try:
            image = self._vision.read(
                str(arguments.get("path", "")), allowed=self._allowed
            )
            described = self._vision.describe(
                image, detail, str(arguments.get("question") or "") or None
            )
        except VisionError as exc:
            # A refusal the model can act on - a wrong path, an unsupported
            # format, no vision model configured - rather than an exception
            # that ends the run.
            return Result(tool=self.name, ok=False, output=str(exc))

        return Result(
            tool=self.name,
            ok=True,
            output=described.text,
            data={"digest": described.digest, "model": described.model},
        )
