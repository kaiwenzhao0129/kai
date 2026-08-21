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

from kai.backend.deps import BrainDep
from kai.backend.errors import status_for
from kai.backend.schemas import ChatRequest, ChatResponse
from kai.brain import Brain
from kai.brain.messages import Message
from kai.errors import KaiError
from kai.logging import get_logger

log = get_logger(__name__)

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
def chat(request: ChatRequest, brain: BrainDep) -> ChatResponse:
    """Single-turn completion.

    `history` is supplied by the caller because the brain is stateless. Once the
    memory module exists it will populate this; until then the client owns its
    own context.
    """
    history = [Message(role=t.role, content=t.content) for t in request.history]
    messages = brain.build_messages(
        request.prompt, system=request.system, history=history
    )
    completion = brain.complete(messages)
    return ChatResponse(
        text=completion.text,
        model=completion.model,
        provider=brain.provider,
        tokens=completion.tokens,
        duration_s=completion.duration_s,
        tokens_per_second=completion.tokens_per_second,
    )


def _sse(event: str, data: dict) -> str:
    """One Server-Sent Events frame."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _stream_events(brain: Brain, request: ChatRequest) -> Iterator[str]:
    """Translate brain fragments into SSE frames.

    Failures are reported as an `error` event rather than an HTTP status,
    because the status line is already sent by the time generation starts. A
    client must therefore treat `error` as a real failure, not a message.
    """
    history = [Message(role=t.role, content=t.content) for t in request.history]
    try:
        for fragment in brain.stream(
            request.prompt, system=request.system, history=history
        ):
            yield _sse("token", {"text": fragment})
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
    yield _sse("done", {"model": brain.model, "provider": brain.provider})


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
def chat_stream(request: ChatRequest, brain: BrainDep) -> StreamingResponse:
    """Streaming counterpart to `POST /chat`.

    On a backend that cannot stream, the whole answer arrives as one `token`
    frame, so clients need only one code path.
    """
    return StreamingResponse(
        _stream_events(brain, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # Tell any reverse proxy not to buffer, which would defeat the
            # entire point by delivering everything at the end.
            "X-Accel-Buffering": "no",
        },
    )
