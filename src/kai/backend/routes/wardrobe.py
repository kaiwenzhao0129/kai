"""Saved looks per outfit set. The rules are in `backend/wardrobe_presets.py`."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from kai.backend.wardrobe_presets import PresetError, WardrobePresets

router = APIRouter(prefix="/wardrobe", tags=["wardrobe"])


def get_presets(request: Request) -> WardrobePresets:
    return request.app.state.wardrobe_presets


PresetsDep = Annotated[WardrobePresets, Depends(get_presets)]


@router.get("/presets", summary="Every saved look, by set")
def all_presets(presets: PresetsDep) -> dict[str, dict[str, Any]]:
    return presets.all()


@router.put(
    "/presets/{set_id}",
    summary="Save the look for one set",
    responses={422: {"description": "Not a set id, or not a preset"}},
)
def save(
    set_id: str, presets: PresetsDep, preset: Annotated[dict[str, Any], Body()]
) -> dict[str, Any]:
    try:
        return presets.save(set_id, preset)
    except PresetError as exc:
        raise HTTPException(422, str(exc)) from None


@router.delete("/presets/{set_id}", summary="Forget the look for one set")
def forget(set_id: str, presets: PresetsDep) -> dict[str, bool]:
    return {"removed": presets.delete(set_id)}
