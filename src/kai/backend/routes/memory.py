"""Memory endpoints.

Traffic control again: these translate HTTP into memory's vocabulary. The one
place the backend does real composition is `/memory/summarise`, where it hands
the brain to memory as a summariser - which is the backend's job precisely
because neither module is allowed to import the other.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Query, Request
from pydantic import BaseModel

from kai.backend.deps import ConfigDep, InterfaceDep, KnowledgeDep, MemoryDep
from kai.backend.schemas import (
    AddTurnRequest,
    Candidate,
    ConversationResponse,
    CorrectMemoryRequest,
    MemoryRecord,
    SearchMemoryRequest,
    StoreMemoryRequest,
    SummariseRequest,
    TurnResponse,
)
from kai.logging import get_logger
from kai.memory import Kind, Record
from kai.router import TaskKind

log = get_logger(__name__)

router = APIRouter(prefix="/memory", tags=["memory"])


class ActiveConversationRequest(BaseModel):
    preferred_id: int | None = None
    new_chat: bool = False


class AutomaticLearningRequest(BaseModel):
    enabled: bool


class AutomaticLearningResponse(BaseModel):
    enabled: bool
    configured: bool


def _active_day() -> str:
    return datetime.now().date().isoformat()


@router.get("/learning", response_model=AutomaticLearningResponse)
def get_automatic_learning(
    memory: MemoryDep, config: ConfigDep
) -> AutomaticLearningResponse:
    """Read the persistent owner preference; the existing API token is required."""
    return AutomaticLearningResponse(
        enabled=memory.automatic_learning_enabled,
        configured=config.memory.distil_enabled,
    )


@router.put("/learning", response_model=AutomaticLearningResponse)
def set_automatic_learning(
    request: AutomaticLearningRequest, memory: MemoryDep, config: ConfigDep
) -> AutomaticLearningResponse:
    """Pause or resume automatic distillation without changing explicit memory."""
    memory.set_automatic_learning_enabled(request.enabled)
    return AutomaticLearningResponse(
        enabled=memory.automatic_learning_enabled,
        configured=config.memory.distil_enabled,
    )


@router.get("/conversations/active", response_model=ConversationResponse | None)
def current_active_conversation(memory: MemoryDep) -> ConversationResponse | None:
    conversation = memory.current_active_conversation(_active_day())
    if conversation is None:
        return None
    return ConversationResponse(
        id=conversation.id,
        title=conversation.title,
        started_at=conversation.started_at.isoformat(),
        turn_count=conversation.turn_count,
    )


@router.post("/conversations/active", response_model=ConversationResponse)
def claim_active_conversation(
    body: ActiveConversationRequest, memory: MemoryDep
) -> ConversationResponse:
    conversation = memory.active_conversation(
        _active_day(), new=body.new_chat, preferred_id=body.preferred_id
    )
    return ConversationResponse(
        id=conversation.id,
        title=conversation.title,
        started_at=conversation.started_at.isoformat(),
        turn_count=conversation.turn_count,
    )


SUMMARY_PROMPT = (
    "Summarise this conversation in two or three sentences. Keep decisions, "
    "preferences and facts worth remembering; drop pleasantries.\n\n"
)


def _to_schema(record: Record) -> MemoryRecord:
    return MemoryRecord(
        id=record.id,
        kind=record.kind.value,
        content=record.content,
        subject=record.subject,
        importance=record.importance,
        source=record.source,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
        confirmed_at=(record.confirmed_at.isoformat() if record.confirmed_at else None),
        evidence=record.evidence,
        persona_id=record.persona_id,
    )


@router.post("/store", response_model=MemoryRecord, summary="Remember something")
def store(request: StoreMemoryRequest, memory: MemoryDep) -> MemoryRecord:
    """Idempotent: storing identical content returns the existing memory."""
    return _to_schema(
        memory.store(
            request.content,
            kind=Kind(request.kind),
            subject=request.subject,
            importance=request.importance,
            source="api",
            persona_id=request.persona_id,
        )
    )


@router.post("/search", response_model=list[MemoryRecord], summary="Search memories")
def search(request: SearchMemoryRequest, memory: MemoryDep) -> list[MemoryRecord]:
    """Keyword search, best match first. Not semantic — see docs/memory.md."""
    records = memory.search(
        request.query,
        kind=Kind(request.kind) if request.kind else None,
        limit=request.limit,
    )
    return [_to_schema(record) for record in records]


@router.get(
    "/recall", response_model=list[MemoryRecord], summary="Most important memories"
)
def recall(memory: MemoryDep, limit: int = 10) -> list[MemoryRecord]:
    return [_to_schema(record) for record in memory.recall(limit=limit)]


@router.get(
    "/observed",
    response_model=list[MemoryRecord],
    summary="What Kai worked out and you have not agreed to",
)
def observed(
    memory: MemoryDep,
    kind: Kind | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[MemoryRecord]:
    """Nothing here is hidden - it is all recalled and searchable like any
    other memory. What it is not is *acting*: an unconfirmed preference does
    not shape replies. This is how you see what Kai would like to assume."""
    return [_to_schema(r) for r in memory.observed(kind=kind, limit=limit)]


@router.get(
    "/candidates",
    response_model=list[Candidate],
    summary="Preferences ready to become part of who Kai is",
)
def candidates(
    memory: MemoryDep, limit: int = Query(default=10, ge=1, le=50)
) -> list[Candidate]:
    """The top of `specs/phase-4.md` §4's ladder, reported and not acted on.

    Two gates in series, and both must be open: the preference has been agreed
    to (so it is allowed to shape replies at all), and it has been arrived at
    from at least three distinct sources (so no one conversation put it here).

    Nothing is promoted by reading this. `POST /personality/traits` is where a
    person decides, and it asks for the adjective - because a preference is a
    sentence and a trait is an adjective, and turning one into the other is a
    judgement rather than a transformation.
    """
    return [
        Candidate(memory=_to_schema(record), sources=memory.evidence_for(record.id))
        for record in memory.candidates(limit=limit)
    ]


@router.get("/export", summary="Export retained long-term memory")
def export_memory(memory: MemoryDep) -> dict:
    return {
        "memories": [
            {
                **_to_schema(record).model_dump(),
                "sources": sources,
                "origin": "explicit correction"
                if (record.source or "").startswith("user:correction:")
                else "summary"
                if record.kind is Kind.SUMMARY
                else "explicit"
                if record.confirmed
                else "inferred",
            }
            for record, sources in memory.export()
        ]
    }


@router.post(
    "/{memory_id}/confirm",
    response_model=MemoryRecord,
    summary="Agree that an inferred memory may act",
    responses={404: {"description": "No memory with that id"}},
)
def confirm(memory_id: int, memory: MemoryDep) -> MemoryRecord:
    """The rung the growth ladder turns on.

    `specs/phase-4.md` is explicit that no single conversation may permanently
    redefine Kai. This is where a person says otherwise, about one particular
    thing, deliberately. There is no bulk confirm and that is not an oversight:
    agreeing to eleven things at once is not agreeing to eleven things.
    """
    return _to_schema(memory.confirm(memory_id))


@router.delete("/{memory_id}", status_code=204, summary="Forget permanently")
def forget(memory_id: int, memory: MemoryDep, knowledge: KnowledgeDep) -> None:
    """Anything that remembers must be able to be told to stop - including
    the relations the knowledge graph read out of it."""
    memory.forget(memory_id)
    knowledge.forget_memory(memory_id)


@router.put("/{memory_id}", response_model=MemoryRecord, summary="Correct a memory")
def correct(
    memory_id: int,
    request: CorrectMemoryRequest,
    memory: MemoryDep,
    knowledge: KnowledgeDep,
) -> MemoryRecord:
    # Relations extracted from the old wording must not survive the correction.
    corrected = memory.correct(memory_id, request.content)
    knowledge.forget_memory(memory_id)
    return _to_schema(corrected)


# -- conversations ------------------------------------------------------------


@router.get(
    "/conversations",
    response_model=list[ConversationResponse],
    summary="Recent conversations",
)
def list_conversations(memory: MemoryDep, limit: int = 20):
    """Most recently active first, so "which one was I in" is the first row."""
    return [
        ConversationResponse(
            id=c.id,
            title=c.title,
            started_at=c.started_at.isoformat(),
            turn_count=c.turn_count,
        )
        for c in memory.conversations(limit=limit)
    ]


def _distil_closed(app) -> None:
    from kai.backend.nightly import distil_settled, distilling_brain

    config = app.state.config
    try:
        brain, interface = distilling_brain(
            config,
            app.state.brain,
            getattr(app.state, "interface", None),
            getattr(app.state, "brains", None),
        )
        distil_settled(
            config.memory,
            memory=app.state.memory,
            brain=brain,
            interface=interface,
            knowledge=getattr(app.state, "knowledge", None),
            limit=3,
            idle_seconds=0,
        )
    except Exception:
        log.exception("could not distil the conversations that just closed")


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    summary="Start a conversation",
)
def start_conversation(
    memory: MemoryDep,
    request: Request,
    background: BackgroundTasks,
    title: str | None = None,
):
    conversation = memory.start_conversation(title)
    if request.app.state.config.memory.distil_on_close:
        # Nothing ever says a conversation is over - but starting the next one
        # comes close. Distil what came before now, after this response has
        # gone, so Kai already remembers it when the first message arrives.
        background.add_task(_distil_closed, request.app)
    return ConversationResponse(
        id=conversation.id,
        title=conversation.title,
        started_at=conversation.started_at.isoformat(),
        turn_count=conversation.turn_count,
    )


@router.post(
    "/conversations/{conversation_id}/turns",
    response_model=TurnResponse,
    summary="Record a turn",
)
def add_turn(
    conversation_id: int, request: AddTurnRequest, memory: MemoryDep
) -> TurnResponse:
    turn = memory.add_turn(conversation_id, request.role, request.content)
    return TurnResponse(
        id=turn.id,
        conversation_id=turn.conversation_id,
        role=turn.role,
        content=turn.content,
        created_at=turn.created_at.isoformat(),
        device_id=turn.device_id,
    )


@router.delete(
    "/conversations/{conversation_id}",
    status_code=204,
    summary="Forget a whole conversation",
    responses={404: {"description": "No conversation with that id"}},
)
def forget_conversation(conversation_id: int, memory: MemoryDep) -> None:
    """The other half of "anything that remembers must be able to be told to
    stop", which was stated four routes above and only half built.

    `Memory.delete_conversation` has existed and been tested since Module 5.
    Nothing exposed it, so a memory could be forgotten and a *conversation*
    could not - and a conversation is where verbatim text lives. Found the
    honest way: a live access token was typed into the chat box by mistake, and
    there turned out to be no way to take it back out.

    Deletes the turns with it, by foreign key. There is no soft delete and no
    undo, which is the only reading of "forget" worth offering: a record that
    survives being deleted is not one somebody can rely on having removed.
    """
    memory.delete_conversation(conversation_id)


@router.get(
    "/conversations/{conversation_id}/turns",
    response_model=list[TurnResponse],
    summary="Conversation history",
)
def history(
    conversation_id: int, memory: MemoryDep, limit: int | None = None
) -> list[TurnResponse]:
    return [
        TurnResponse(
            id=turn.id,
            conversation_id=turn.conversation_id,
            role=turn.role,
            content=turn.content,
            created_at=turn.created_at.isoformat(),
            device_id=turn.device_id,
        )
        for turn in memory.history(conversation_id, limit=limit)
    ]


@router.post(
    "/summarise",
    response_model=MemoryRecord,
    summary="Compress a conversation into a long-term memory",
)
def summarise(
    request: SummariseRequest, memory: MemoryDep, interface: InterfaceDep
) -> MemoryRecord:
    """The backend composes the interface and memory here.

    Memory cannot import the brain (it would gain AI logic) and the brain
    cannot import memory (it would stop being stateless). Joining them is
    exactly what this layer is for - and since Module 24 the join goes through
    the one door, so this is `CLASSIFICATION`: short, structured, frequent, and
    wanting the smallest model that can do it rather than the largest one
    configured.
    """
    record = memory.summarize(
        request.conversation_id,
        lambda transcript: interface.text(
            SUMMARY_PROMPT + transcript, kind=TaskKind.CLASSIFICATION
        ),
        subject=request.subject,
    )
    return _to_schema(record)
