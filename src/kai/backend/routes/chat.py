"""Chat endpoint.

This is traffic control, not intelligence. It converts a request into the
brain's vocabulary, calls it, and converts the result back. There is no prompt
construction, no model selection and no conversation state here - each of those
belongs to a module that owns it.
"""

from __future__ import annotations

from fastapi import APIRouter

from kai.backend.deps import BrainDep
from kai.backend.schemas import ChatRequest, ChatResponse
from kai.brain.messages import Message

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
