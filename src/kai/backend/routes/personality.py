"""Personality endpoints.

`GET` shows the profile **and the rendered prompt**, because the interesting
question is not what the fields say but what the model actually receives.
`PUT` replaces the profile and writes it to disk.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from kai.backend.deps import PersonalityDep
from kai.backend.schemas import PersonalityProfile, PersonalityResponse
from kai.personality import Personality

router = APIRouter(prefix="/personality", tags=["personality"])


def _response(personality: Personality) -> PersonalityResponse:
    return PersonalityResponse(
        profile=PersonalityProfile(**personality.profile.as_dict()),
        system_prompt=personality.system_prompt(),
        path=str(personality.path) if personality.path else None,
    )


@router.get("", response_model=PersonalityResponse, summary="Current personality")
def get_personality(personality: PersonalityDep) -> PersonalityResponse:
    return _response(personality)


@router.put("", response_model=PersonalityResponse, summary="Replace personality")
def put_personality(
    profile: PersonalityProfile, request: Request, personality: PersonalityDep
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
    return _response(updated)
