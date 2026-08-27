"""Chat endpoint.

This is traffic control, not intelligence. It converts a request into the
brain's vocabulary, calls it, and converts the result back. There is no prompt
construction, no model selection and no conversation state here - each of those
belongs to a module that owns it.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from kai.backend import agent
from kai.backend import mood as mood_marker
from kai.backend.deps import (
    BrainDep,
    ConfigDep,
    DeviceDep,
    KnowledgeDep,
    MemoryDep,
    PersonalityDep,
    ToolsDep,
)
from kai.backend.device import Device
from kai.backend.errors import status_for
from kai.backend.schemas import ChatRequest, ChatResponse
from kai.brain import Brain
from kai.brain.messages import Message
from kai.errors import KaiError
from kai.knowledge import Knowledge
from kai.logging import get_logger
from kai.memory import Memory
from kai.personality import Personality

log = get_logger(__name__)

HISTORY_TURNS = 20
"""How much of a conversation is replayed to the model.

A turn count, which is a cheap first bound and not the real one: twenty long
turns can still exceed the context window. The window itself is enforced by the
brain, which measures the assembled prompt and drops the oldest turns if it does
not fit (`kai/brain/budget.py`). This number decides how much history is worth
*reading from the database*; the brain decides how much of it fits."""

RECALL_LIMIT = 5

MEMORY_PREAMBLE = (
    "Things you remember about this user. Use them when relevant; do not "
    "mention this list.\n"
)

KNOWLEDGE_PREAMBLE = (
    "What you know about the things mentioned, as facts rather than recollections:\n"
)
"""Kept apart from the memory preamble because the two are different kinds of
claim. A memory is something that was said; a relation is something Kai holds to
be true and can name a source for. Blurring them invites the model to treat a
remembered offhand remark as an established fact."""


def _prepare(
    request: ChatRequest,
    brain: Brain,
    memory: Memory,
    personality: Personality | None = None,
    want_mood: bool = False,
    knowledge: Knowledge | None = None,
) -> tuple[list[Message], int]:
    """Assemble the messages for a request, and report memories recalled.

    This is the backend earning its name: it joins memory and brain, neither of
    which may import the other. All the composition lives here so `/chat` and
    `/chat/stream` cannot drift apart.
    """
    if request.conversation_id is not None:
        if request.history:
            raise ValueError(
                "send either conversation_id or history, not both - with a "
                "conversation_id the server owns the history"
            )
        history = [
            Message(role=turn.role, content=turn.content)  # type: ignore[arg-type]
            for turn in memory.history(request.conversation_id, limit=HISTORY_TURNS)
            if turn.role in ("user", "assistant", "system")
        ]
    else:
        history = [Message(role=t.role, content=t.content) for t in request.history]

    recalled = 0
    context = None
    system = request.system
    if request.recall:
        records = memory.context_for(request.prompt, limit=RECALL_LIMIT)
        recalled = len(records)
        if records:
            remembered = "\n".join(f"- ({r.kind.value}) {r.content}" for r in records)
            # Deliberately not folded into the system prompt: recall varies per
            # question, and anything that varies must sit behind everything
            # stable or it invalidates the server's KV cache every turn. See
            # Brain.build_messages().
            context = f"{MEMORY_PREAMBLE}{remembered}"

        # Structure, after sentences. Memory answers "what did I say about X";
        # knowledge answers "what is X and what is it part of", and a model
        # given both can tell that the gaming PC in a sentence is the machine
        # with the RX 9070 XT in it. Appended to the same block for the same
        # cache reason: everything that varies per question sits together,
        # behind everything stable.
        if knowledge is not None:
            known = knowledge.context_for(request.prompt)
            if known:
                block = f"{KNOWLEDGE_PREAMBLE}{known}"
                context = f"{context}\n\n{block}" if context else block

    if system is None:
        system = _base_prompt(brain, personality)
    if want_mood:
        # Appended, not prepended, and always the same text - it rides in front
        # of the conversation, so anything that varies here costs a full prompt
        # evaluation every turn. See Brain.build_messages.
        system = f"{system}\n\n{mood_marker.PREAMBLE}"

    return brain.build_messages(
        request.prompt, system=system, history=history, context=context
    ), recalled


def _base_prompt(brain: Brain, personality: Personality | None) -> str:
    """The personality is the system prompt when one is configured.

    Falling back to the brain's packaged default keeps the brain usable on its
    own - it must not require a personality to function.
    """
    return personality.system_prompt() if personality else brain.system_prompt


def _record(memory: Memory, request: ChatRequest, answer: str) -> None:
    """Persist the exchange, if this belongs to a conversation."""
    if request.conversation_id is None or not answer:
        return
    memory.add_turn(request.conversation_id, "user", request.prompt)
    memory.add_turn(request.conversation_id, "assistant", answer)


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post(
    "",
    response_model=ChatResponse,
    summary="Ask the model a question",
    responses={
        502: {"description": "The model backend failed"},
        503: {"description": "The model backend is unreachable"},
        504: {"description": "The model did not answer in time"},
    },
)
def chat(
    request: ChatRequest,
    brain: BrainDep,
    memory: MemoryDep,
    tools: ToolsDep,
    personality: PersonalityDep,
    device: DeviceDep,
    config: ConfigDep,
    knowledge: KnowledgeDep,
) -> ChatResponse:
    """Single-turn completion.

    Pass `conversation_id` and the server owns the history: it is read from
    memory before the call and both turns are written back after. Pass
    `history` instead and the client owns it, which is what a caller with no
    conversation does.
    """
    messages, recalled = _prepare(
        request, brain, memory, personality, config.backend.mood, knowledge
    )

    used: list[dict] = []
    pending = None
    stopped = None
    # Tool calls included: running a tool is part of working the answer out,
    # not a separate mode the device should show differently.
    with device.busy():
        if request.use_tools and tools.enabled:
            # The system prompt gains the rule that tool output is data. It is a
            # hint, not a control - the control is that the loop only runs READ
            # tools. See kai/backend/agent.py.
            messages = (
                [
                    Message(
                        role="system",
                        content=f"{messages[0].content}\n\n{agent.TOOL_PREAMBLE}",
                    ),
                    *messages[1:],
                ]
                if messages and messages[0].role == "system"
                else [
                    Message(role="system", content=agent.TOOL_PREAMBLE),
                    *messages,
                ]
            )
            outcome = agent.run(brain, tools, messages)
            completion = outcome.completion
            used = outcome.executed
            pending = outcome.pending
            stopped = outcome.stopped
        else:
            completion = brain.complete(messages)

    # The marker never leaves the server: clients predate it and cannot be
    # expected to strip something they were not written to expect.
    answer = completion.text
    if config.backend.mood:
        felt, answer = mood_marker.split(answer)
        if felt is not None:
            device.update(emotion=felt)

    # A turn that stopped for confirmation is not an answer, so it is not
    # recorded as one.
    if pending is None:
        _record(memory, request, answer)

    return ChatResponse(
        text=answer,
        model=completion.model,
        provider=brain.provider,
        tokens=completion.tokens,
        duration_s=completion.duration_s,
        tokens_per_second=completion.tokens_per_second,
        conversation_id=request.conversation_id,
        recalled=recalled,
        tools_used=used,
        pending_tool=pending,
        stopped=stopped,
    )


def _sse(event: str, data: dict) -> str:
    """One Server-Sent Events frame."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _stream_events(
    brain: Brain,
    memory: Memory,
    device: Device,
    request: ChatRequest,
    personality: Personality | None = None,
    want_mood: bool = False,
    knowledge: Knowledge | None = None,
) -> Iterator[str]:
    """Translate brain fragments into SSE frames.

    Failures are reported as an `error` event rather than an HTTP status,
    because the status line is already sent by the time generation starts. A
    client must therefore treat `error` as a real failure, not a message.
    """
    collected: list[str] = []
    stripper = mood_marker.Stripper() if want_mood else None
    try:
        messages, recalled = _prepare(
            request, brain, memory, personality, want_mood, knowledge
        )
        yield _sse("start", {"recalled": recalled})
        # Held across the whole generation, and released even if the client
        # hangs up mid-stream: closing this generator raises GeneratorExit here,
        # which still runs the exit. A stream abandoned halfway must not leave
        # the device stuck on `thinking` with nothing left to correct it.
        with device.busy():
            for fragment in brain.complete_stream(messages):
                if stripper is not None:
                    was = stripper.mood
                    fragment = stripper.feed(fragment)
                    if stripper.mood is not None and was is None:
                        # As early as it can be known, which is the point: the
                        # face should change as Kai starts speaking, not after.
                        device.update(emotion=stripper.mood)
                    if not fragment:
                        continue
                collected.append(fragment)
                yield _sse("token", {"text": fragment})
            if stripper is not None and (tail := stripper.flush()):
                collected.append(tail)
                yield _sse("token", {"text": tail})
    except KaiError as exc:
        status, hint = status_for(exc)
        log.error("stream failed: %s: %s", type(exc).__name__, exc)
        yield _sse(
            "error",
            {
                "error": type(exc).__name__,
                "detail": str(exc),
                "hint": hint,
                "status": status,
            },
        )
        return
    except ValueError as exc:
        log.warning("invalid stream request: %s", exc)
        yield _sse("error", {"error": "ValueError", "detail": str(exc), "status": 422})
        return

    # Only record a completed exchange. A stream that failed or was abandoned
    # should not leave a half-answer in memory presented as fact.
    _record(memory, request, "".join(collected))
    yield _sse(
        "done",
        {
            "model": brain.model,
            "provider": brain.provider,
            "conversation_id": request.conversation_id,
        },
    )


@router.post(
    "/stream",
    summary="Ask the model, streaming the answer as it is generated",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": (
                "Server-Sent Events: `token` frames carrying text, then "
                "`done`. A failure after generation begins arrives as an "
                "`error` frame, not an HTTP status."
            ),
        }
    },
)
def chat_stream(
    request: ChatRequest,
    brain: BrainDep,
    memory: MemoryDep,
    personality: PersonalityDep,
    device: DeviceDep,
    config: ConfigDep,
    knowledge: KnowledgeDep,
) -> StreamingResponse:
    """Streaming counterpart to `POST /chat`.

    On a backend that cannot stream, the whole answer arrives as one `token`
    frame, so clients need only one code path.
    """
    return StreamingResponse(
        _stream_events(
            brain,
            memory,
            device,
            request,
            personality,
            config.backend.mood,
            knowledge,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # Tell any reverse proxy not to buffer, which would defeat the
            # entire point by delivering everything at the end.
            "X-Accel-Buffering": "no",
        },
    )
