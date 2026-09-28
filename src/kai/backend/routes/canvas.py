"""The canvas: what Kai is showing beside the avatar.

`GET /canvas` is what the page fetches when the device stream's `canvas`
revision moves. The rest are for clients and the page's own controls; Kai puts
things up through the `show`, `clear_canvas` and `set_scene` tools. The rules
live in `kai/canvas/`.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from kai.backend.deps import CanvasDep
from kai.backend.schemas import CanvasScene, CanvasShow, CanvasView
from kai.canvas import CanvasError

router = APIRouter(prefix="/canvas", tags=["canvas"])


@router.get("", response_model=CanvasView, summary="What is on the board")
def board(canvas: CanvasDep) -> CanvasView:
    return CanvasView(**canvas.snapshot())


@router.post(
    "/items",
    response_model=CanvasView,
    summary="Put something on the board",
    responses={422: {"description": "Not something the board can show"}},
)
def show(item: CanvasShow, canvas: CanvasDep) -> CanvasView:
    try:
        canvas.show(
            item.kind,
            item.title,
            lines=item.lines,
            slot=item.slot,
            seconds=item.minutes * 60 if item.minutes is not None else None,
            shape=item.shape,
            color=item.color,
        )
    except CanvasError as exc:
        raise HTTPException(422, str(exc)) from None
    return CanvasView(**canvas.snapshot())


@router.delete("/items/{slot}", response_model=CanvasView, summary="Clear one place")
def clear_slot(slot: str, canvas: CanvasDep) -> CanvasView:
    try:
        canvas.clear(slot)
    except CanvasError as exc:
        raise HTTPException(422, str(exc)) from None
    return CanvasView(**canvas.snapshot())


@router.delete("", response_model=CanvasView, summary="Clear the board")
def clear(canvas: CanvasDep) -> CanvasView:
    canvas.clear()
    return CanvasView(**canvas.snapshot())


@router.put(
    "/scene",
    response_model=CanvasView,
    summary="Change the scene behind the avatar",
    responses={422: {"description": "No such scene"}},
)
def scene(body: CanvasScene, canvas: CanvasDep) -> CanvasView:
    try:
        canvas.set_scene(body.scene)
    except CanvasError as exc:
        raise HTTPException(422, str(exc)) from None
    return CanvasView(**canvas.snapshot())
