"""Knowledge endpoints.

`POST /knowledge/learn` is the one to read closely: it is the only route that
lets a model write facts, and everything it writes is stamped `model` so
`DELETE /knowledge/source/model` undoes the lot.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from kai.backend.deps import BrainDep, KnowledgeDep
from kai.backend.schemas import (
    EntityResponse,
    LearnRequest,
    NeighbourhoodResponse,
    NewEntityRequest,
    RelateRequest,
    RelationResponse,
)
from kai.knowledge import Entity, Kind, Neighbourhood, Relation, Source

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _entity(entity: Entity) -> EntityResponse:
    return EntityResponse(
        id=entity.id,
        name=entity.name,
        kind=entity.kind.value,
        aliases=list(entity.aliases),
        attributes=entity.attributes,
        note=entity.note,
        source=entity.source.value,
    )


def _relation(relation: Relation) -> RelationResponse:
    return RelationResponse(
        id=relation.id,
        subject=relation.subject,
        predicate=relation.predicate,
        object=relation.object,
        subject_id=relation.subject_id,
        object_id=relation.object_id,
        source=relation.source.value,
        detail=relation.detail,
        memory_id=relation.memory_id,
    )


def _neighbourhood(found: Neighbourhood) -> NeighbourhoodResponse:
    return NeighbourhoodResponse(
        root=_entity(found.root),
        depth=found.depth,
        entities=[_entity(e) for e in found.entities],
        relations=[_relation(r) for r in found.relations],
        rendered=found.render(),
    )


@router.post("/entities", response_model=EntityResponse, summary="Add or merge")
def add_entity(request: NewEntityRequest, knowledge: KnowledgeDep) -> EntityResponse:
    """Merges into an existing entity of the same kind and name.

    Merging rather than replacing: learning a new alias must not discard the
    attributes something already had.
    """
    return _entity(
        knowledge.add(
            request.name,
            Kind(request.kind),
            aliases=request.aliases,
            attributes=request.attributes,
            note=request.note,
        )
    )


@router.get("/entities", response_model=list[EntityResponse], summary="What Kai knows")
def entities(
    knowledge: KnowledgeDep,
    kind: Kind | None = None,
    q: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[EntityResponse]:
    found = knowledge.search(q, limit) if q else knowledge.list(kind=kind, limit=limit)
    return [_entity(e) for e in found]


@router.get("/entities/{entity_id}", response_model=NeighbourhoodResponse)
def entity(
    entity_id: int,
    knowledge: KnowledgeDep,
    depth: int = Query(default=1, ge=1, le=3),
) -> NeighbourhoodResponse:
    """One entity and what reaches it."""
    return _neighbourhood(knowledge.around(entity_id, depth))


@router.delete("/entities/{entity_id}", summary="Forget a thing entirely")
def forget_entity(entity_id: int, knowledge: KnowledgeDep) -> dict[str, bool]:
    """Removes the entity and every edge touching it."""
    return {"deleted": knowledge.forget_entity(entity_id)}


@router.post(
    "/relations", response_model=RelationResponse, summary="Connect two things"
)
def relate(request: RelateRequest, knowledge: KnowledgeDep) -> RelationResponse:
    """Either end is created if it is named and unknown.

    Idempotent: asserting the same fact twice changes nothing, which is what
    stops a graph growing without learning.
    """
    return _relation(
        knowledge.relate(
            request.subject,
            request.predicate,
            request.object,
            subject_kind=Kind(request.subject_kind),
            object_kind=Kind(request.object_kind),
            detail=request.detail,
        )
    )


@router.get(
    "/conflicts",
    response_model=list[RelationResponse],
    summary="What is already claimed",
)
def conflicts(
    subject: str, predicate: str, knowledge: KnowledgeDep
) -> list[RelationResponse]:
    """Existing claims for one subject and predicate.

    Surfaced rather than resolved: a machine can genuinely run two models, so an
    automatic overwrite would destroy a true fact to make room for another.
    """
    return [_relation(r) for r in knowledge.conflicts(subject, predicate)]


@router.delete("/relations/{relation_id}", summary="Unlearn one fact")
def forget_relation(relation_id: int, knowledge: KnowledgeDep) -> dict[str, bool]:
    return {"deleted": knowledge.forget_relation(relation_id)}


@router.delete("/source/{source}", summary="Undo everything one source claimed")
def forget_source(source: Source, knowledge: KnowledgeDep) -> dict[str, int]:
    """How a bad extraction run is undone without touching what a person said."""
    return {"removed": knowledge.forget(source)}


@router.get("/context", response_model=dict, summary="What Kai knows about this text")
def context(
    text: str, knowledge: KnowledgeDep, depth: int = Query(default=1, ge=1, le=3)
) -> dict:
    """The rendering that goes into a prompt. Empty when nothing is recognised."""
    return {"context": knowledge.context_for(text, depth=depth)}


@router.post(
    "/learn",
    response_model=list[RelationResponse],
    summary="Read facts out of text",
)
def learn(
    request: LearnRequest, knowledge: KnowledgeDep, brain: BrainDep
) -> list[RelationResponse]:
    """Have the model propose relationships, and record them as `model`.

    The model proposes; the module decides what a relation is. Everything
    written here is attributable and removable in one call.
    """
    learned = knowledge.learn(request.text, brain.ask, memory_id=request.memory_id)
    return [_relation(r) for r in learned]
