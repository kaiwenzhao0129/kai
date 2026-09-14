"""Personality endpoints.

`GET` shows the profile **and the rendered prompt**, because the interesting
question is not what the fields say but what the model actually receives.
`PUT` replaces the profile and writes it to disk.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from kai.backend.deps import MoodDep, PersonalityDep
from kai.backend.schemas import PersonalityProfile, PersonalityResponse
from kai.personality import Personality
from kai.personality.models import CHANGED_BY, Layer
from kai.personality.mood import Mood

router = APIRouter(prefix="/personality", tags=["personality"])


def _response(
    personality: Personality, mood: Mood | None = None
) -> PersonalityResponse:
    profile = personality.profile
    layers: dict[str, dict[str, object]] = dict(profile.layers())
    # The fourth layer, which is deliberately not a field on the profile. Shown
    # beside the other three so "identity, character, conduct, dynamic" is a
    # thing a caller can see rather than a claim in a document.
    layers[Layer.DYNAMIC.value] = {"mood": mood.current if mood is not None else None}
    return PersonalityResponse(
        profile=PersonalityProfile(**profile.as_dict()),
        system_prompt=personality.system_prompt(),
        layers=layers,
        changed_by={layer.value: why for layer, why in CHANGED_BY.items()},
        acting_traits=[trait.rendered() for trait in profile.acting_traits()],
        path=str(personality.path) if personality.path else None,
    )


@router.get("", response_model=PersonalityResponse, summary="Current personality")
def get_personality(personality: PersonalityDep, mood: MoodDep) -> PersonalityResponse:
    return _response(personality, mood)


@router.put("", response_model=PersonalityResponse, summary="Replace personality")
def put_personality(
    profile: PersonalityProfile,
    request: Request,
    personality: PersonalityDep,
    mood: MoodDep,
) -> PersonalityResponse:
    """Replace the whole profile and persist it.

    A whole-object replace rather than a patch: a personality assembled from
    partial updates is hard to reason about, and the object is small enough
    that sending all of it is no burden.
    """
    updated = Personality(Personality.parse(profile.model_dump()), personality.path)
    if updated.path is not None:
        updated.save()
    # Replace it on app.state so the next chat uses it without a restart.
    request.app.state.personality = updated
    return _response(updated, mood)
