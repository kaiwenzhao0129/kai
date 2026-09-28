"""Persona packages: list them, switch between them, serve their assets.

The wardrobe page lists `GET /personas`, shows each `preview.png`, and a click
is `PUT /personas/{id}/activate`. Saying "switch to Rin" does the same through
`/chat` - see `backend/personas.py`.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from kai.backend.deps import PersonalityDep, PersonaServiceDep
from kai.backend.personas import BACK_GREETING, asset_url
from kai.backend.schemas import (
    PersonaActivateRequest,
    PersonaList,
    PersonaSummary,
    PersonaSwap,
)
from kai.personas import ASSETS, AVATAR, BUILTIN, PREVIEW

router = APIRouter(prefix="/personas", tags=["personas"])

ASSET_MAX_AGE = 7 * 24 * 60 * 60
"""A week, like the avatar's models. URLs carry the package's version, so a
replaced file is a new URL rather than a stale cache hit."""


@router.get("", response_model=PersonaList, summary="Persona packages")
def list_personas(
    persona: PersonaServiceDep, personality: PersonalityDep
) -> PersonaList:
    """Every installed package, plus Kai herself. Rescans the directory, so a
    package copied into place appears without a restart."""
    packages = persona.personas.scan()
    builtin = PersonaSummary(
        id=BUILTIN,
        display_name=personality.profile.name,
        description="Kai as she is: her own profile, voice and body.",
        preview_url=None,
        avatar_url=None,
        default_language=None,
        greeting=BACK_GREETING,
        builtin=True,
    )
    return PersonaList(
        active=persona.active_id,
        personas=[
            builtin,
            *(
                PersonaSummary(
                    id=p.id,
                    display_name=p.display_name,
                    description=p.description,
                    preview_url=asset_url(p, PREVIEW),
                    avatar_url=asset_url(p, AVATAR),
                    default_language=p.language,
                    greeting=p.greeting,
                    builtin=False,
                )
                for p in packages
            ),
        ],
        broken=dict(persona.personas.broken),
    )


@router.put(
    "/{persona_id}/activate",
    response_model=PersonaSwap,
    summary="Switch to a persona",
    responses={404: {"description": "No such persona package"}},
)
def activate(
    persona_id: str,
    persona: PersonaServiceDep,
    body: PersonaActivateRequest | None = None,
) -> PersonaSwap:
    """Switch now: prompt, voice, a fresh conversation, and the page's body.

    `{"persona_id": ...}` in the body is accepted for clients written against
    `PUT /personality/activate`; the path wins if both are given.
    """
    del body
    try:
        swap = persona.activate(persona_id)
    except KeyError:
        raise HTTPException(404, f"no persona named {persona_id!r}") from None
    return PersonaSwap(**swap.as_dict())


def asset(persona: PersonaServiceDep, persona_id: str, name: str) -> Response:
    """`/avatar/personas/{id}/{name}` - only the two files a page needs."""
    if name not in ASSETS:
        raise HTTPException(404, "not a persona asset")
    package = persona.personas.get(persona_id)
    if package is None:
        raise HTTPException(404, f"no persona named {persona_id!r}")
    path: Path = package.asset(name)
    if not path.is_file():
        raise HTTPException(404, f"{persona_id} has no {name}")
    media = "model/gltf-binary" if name == AVATAR else "image/png"
    response = FileResponse(path, media_type=media)
    response.headers["Cache-Control"] = f"public, max-age={ASSET_MAX_AGE}"
    return response
