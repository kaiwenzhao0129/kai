"""Letting Kai show something, not only say it.

Track B (`specs/language-canvas-persona.md` §6). A list said aloud is gone as
soon as it is said; a timer promised in words is a timer nobody is counting.
These put a note, a timer or a shape on the board beside the avatar, change the
scene behind it, and take things down again.

## Why they are READ

They touch **nothing outside Kai's own screen.** The board is in memory, lives
for minutes, survives no restart and reaches no file, service or person. Showing
a note changes the world exactly as much as saying the same words does - which
is why they run inside the agent loop, which runs READ tools only, and why they
do not ask for confirmation. A confirmation before putting a shopping list on a
screen would guard nothing and break the thing it is asking about, the same
argument `propose_plan` makes for storing an inert plan.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kai.canvas import COLORS, KINDS, SCENES, SHAPES, SLOTS, Canvas, CanvasError
from kai.tools.base import Parameter, Permission, Result


class ShowOnCanvas:
    """Put a note, a timer or a 3D shape on the board beside the avatar."""

    name = "show"
    description = (
        "Show something on the screen beside you, for the user to see: a note or "
        "list (kind='note', lines separated by newlines), a countdown timer "
        "(kind='timer', minutes), or a 3D shape (kind='shape'). Use it for "
        "steps, lists, words to remember, timers, or to display an object. "
        "The board has three places; a fourth thing replaces the oldest."
    )
    permission = Permission.READ
    parameters = (
        Parameter(name="kind", description="What to show", enum=KINDS),
        Parameter(
            name="title",
            description="A short heading, or the timer's name",
            required=False,
        ),
        Parameter(
            name="lines",
            description="The note's lines, separated by newlines or semicolons",
            required=False,
        ),
        Parameter(
            name="minutes",
            description="How long the timer runs, in minutes (0.5 = 30 seconds)",
            required=False,
            type="number",
        ),
        Parameter(
            name="shape",
            description="Which shape, for kind='shape'",
            required=False,
            enum=SHAPES,
        ),
        Parameter(
            name="color",
            description=f"The shape's colour: {', '.join(COLORS)}",
            required=False,
        ),
        Parameter(
            name="slot",
            description="Where: left, right or top. Omit to use a free place",
            required=False,
            enum=SLOTS,
        ),
    )

    def __init__(self, canvas: Canvas) -> None:
        self._canvas = canvas

    def run(self, arguments: Mapping[str, Any]) -> Result:
        minutes = arguments.get("minutes")
        try:
            item = self._canvas.show(
                str(arguments.get("kind") or ""),
                str(arguments.get("title") or ""),
                lines=str(arguments.get("lines") or ""),
                slot=str(arguments.get("slot") or "") or None,
                seconds=float(minutes) * 60 if minutes is not None else None,
                shape=str(arguments.get("shape") or "") or None,
                color=str(arguments.get("color") or "") or None,
            )
        except (CanvasError, ValueError, TypeError) as exc:
            return Result(tool=self.name, ok=False, output=str(exc))
        what = {
            "note": f"a note titled {item.title!r}",
            "timer": f"a {item.title} timer, counting down now",
            "shape": f"a {item.shape}",
        }[item.kind]
        return Result(
            tool=self.name,
            ok=True,
            # Said so the model tells the person to look, rather than reading
            # the whole note aloud again as though it were not on the screen.
            # The first wording ("refer to it rather than repeating it") still
            # got all seven coffee steps read out on 2026-09-28, so it is blunt.
            output=(
                f"Showing {what} on the {item.slot} of the board. The user can "
                f"already see it. Do NOT list its contents in your reply: say "
                f"in one short sentence that it is on the screen."
            ),
            data={"id": item.id, "slot": item.slot, "kind": item.kind},
        )


class ClearCanvas:
    """Take things off the board."""

    name = "clear_canvas"
    description = (
        "Remove what you are showing on the screen: one place (left, right or "
        "top), or everything when no slot is given. Use when the user says to "
        "clear, hide, remove or stop showing something, or cancels a timer."
    )
    permission = Permission.READ
    parameters = (
        Parameter(
            name="slot",
            description="Which place to clear; omit to clear the whole board",
            required=False,
            enum=SLOTS,
        ),
    )

    def __init__(self, canvas: Canvas) -> None:
        self._canvas = canvas

    def run(self, arguments: Mapping[str, Any]) -> Result:
        slot = str(arguments.get("slot") or "") or None
        try:
            gone = self._canvas.clear(slot)
        except CanvasError as exc:
            return Result(tool=self.name, ok=False, output=str(exc))
        where = f"the {slot} of the board" if slot else "the board"
        output = f"Cleared {where}." if gone else f"Nothing was on {where}."
        return Result(tool=self.name, ok=True, output=output, data={"removed": gone})


class SetScene:
    """Change what is behind the avatar."""

    name = "set_scene"
    description = (
        "Change the scene behind you on the screen: 'room' (a warm room with a "
        "window), 'night' (a night sky with stars and the moon) or 'plain' (no "
        "background). Use when the user asks for a different background, room "
        "or setting."
    )
    permission = Permission.READ
    parameters = (Parameter(name="scene", description="Which scene", enum=SCENES),)

    def __init__(self, canvas: Canvas) -> None:
        self._canvas = canvas

    def run(self, arguments: Mapping[str, Any]) -> Result:
        scene = str(arguments.get("scene") or "")
        try:
            changed = self._canvas.set_scene(scene)
        except CanvasError as exc:
            return Result(tool=self.name, ok=False, output=str(exc))
        output = f"The scene is now {scene}." if changed else f"It was already {scene}."
        return Result(tool=self.name, ok=True, output=output, data={"scene": scene})


def canvas_tools(canvas: Canvas | None) -> tuple:
    """The three canvas tools, when there is a board to draw on."""
    if canvas is None:
        return ()
    return (ShowOnCanvas(canvas), ClearCanvas(canvas), SetScene(canvas))
