"""Personality endpoints.

`GET` shows the profile **and the rendered prompt**, because the interesting
question is not what the fields say but what the model actually receives.
`PUT` replaces the profile and writes it to disk.
"""

from __future__ import annotations

from dataclasses import replace

from fastapi import APIRouter, HTTPException, Request

from kai.backend.deps import ConfigDep, MemoryDep, MoodDep, PersonalityDep
from kai.backend.schemas import (
    PersonalityProfile,
    PersonalityResponse,
    PromoteTraitRequest,
)
from kai.errors import MemoryNotFoundError
from kai.logging import get_logger
from kai.memory import EVIDENCE_TO_PROMOTE, Kind
from kai.personality import Personality
from kai.personality.models import (
    CHANGED_BY,
    RELATIONSHIPS,
    Layer,
    Trait,
    relationship_key,
    relationship_text,
)
from kai.personality.mood import Mood

log = get_logger(__name__)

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


def _owner(config) -> str:
    """The person's name for the relationship sentence: the first pinned
    knowledge entity, which is the owner's."""
    return config.backend.pinned[0] if config.backend.pinned else "the owner"


def _relationships(personality: Personality, owner: str) -> dict[str, object]:
    current = personality.profile.relationship
    return {
        "active": relationship_key(current, owner) or "custom",
        "text": current,
        "options": [
            {"id": key, "label": choice.label} for key, choice in RELATIONSHIPS.items()
        ],
    }


@router.get("/relationships", summary="Who Kai is to you, and the choices")
def relationships(personality: PersonalityDep, config: ConfigDep) -> dict[str, object]:
    """`active` is `custom` when the sentence in the profile was written by
    hand; choosing an option replaces it."""
    return _relationships(personality, _owner(config))


@router.put("/relationships/{key}", summary="Choose who Kai is to you")
def choose_relationship(
    key: str, personality: PersonalityDep, config: ConfigDep
) -> dict[str, object]:
    """Swap the one relationship sentence and keep everything else.

    In place, not a new `Personality`: the active persona, and every holder of
    this object, carry on. Her voice, traits, custom instructions and memories
    are not read or written here - the next turn is the same Kai, standing
    somewhere else."""
    if key not in RELATIONSHIPS:
        raise HTTPException(status_code=404, detail=f"no relationship {key!r}")
    owner = _owner(config)
    personality.profile = replace(
        personality.profile, relationship=relationship_text(key, owner)
    )
    if personality.path is not None:
        personality.save()
    log.info("relationship set to %s", key)
    return _relationships(personality, owner)


@router.post(
    "/traits",
    response_model=PersonalityResponse,
    summary="Promote a repeatedly observed preference into a trait",
    responses={
        404: {"description": "No memory with that id"},
        409: {"description": "That memory is not a candidate"},
    },
)
def promote(
    request: PromoteTraitRequest,
    http: Request,
    personality: PersonalityDep,
    memory: MemoryDep,
    mood: MoodDep,
) -> PersonalityResponse:
    """The last rung of `specs/phase-4.md` §4, and the only one a person walks.

        Observed -> Repeated -> Candidate -> Kaiwen confirms -> Learned

    Three things have to be true, and each is checked here rather than assumed
    by whoever calls it:

    - it is a **preference**, because a fact is a recollection and has no
      business becoming a trait;
    - it is **confirmed**, so it is already allowed to shape a reply — a
      preference not trusted with one turn is not trusted with every turn;
    - it has been arrived at from at least `EVIDENCE_TO_PROMOTE` **distinct
      sources**, so that no single conversation can put it here. That sentence
      is `phase-4.md`'s, and this is the line that keeps it.

    `CHANGED_BY` says character changes by "a preference confirmed often enough
    to be promoted". This is that, and it is the only door: `PUT /personality`
    can still write any trait by hand, deliberately, because a person editing
    their assistant directly is not the thing this gate exists to stop.

    The adjective comes from the caller. A preference is a sentence and a trait
    is an adjective; turning one into the other is a judgement, and neither
    module involved is allowed to reason.
    """
    try:
        record = memory.get(request.memory_id)
    except MemoryNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if record.kind is not Kind.PREFERENCE:
        raise HTTPException(
            status_code=409,
            detail=(
                f"memory {record.id} is a {record.kind.value}, and only a "
                "preference can become a trait"
            ),
        )
    if not record.confirmed:
        raise HTTPException(
            status_code=409,
            detail=(
                f"memory {record.id} has not been agreed to, so it does not "
                "shape a single reply yet - confirm it before promoting it"
            ),
        )
    if record.evidence < EVIDENCE_TO_PROMOTE:
        raise HTTPException(
            status_code=409,
            detail=(
                f"memory {record.id} has been arrived at from "
                f"{record.evidence} source(s); {EVIDENCE_TO_PROMOTE} distinct "
                "sources are needed, so that no one conversation decides this"
            ),
        )

    name = request.trait.strip()
    # Replaced rather than appended if it is already there, so promoting the
    # same preference twice raises a strength instead of rendering "You are
    # concise, concise."
    kept = tuple(t for t in personality.profile.traits if t.name != name)
    updated = Personality(
        replace(
            personality.profile,
            traits=(*kept, Trait(name, request.strength)),
        ),
        personality.path,
    )
    if updated.path is not None:
        updated.save()
    http.app.state.personality = updated
    log.info(
        "promoted memory #%s to trait %r at %.2f (%d sources)",
        record.id,
        name,
        request.strength,
        record.evidence,
    )
    return _response(updated, mood)
