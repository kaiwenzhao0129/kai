"""Mapping Kai's errors onto HTTP.

Modules raise domain errors and know nothing about status codes; this is the one
place that translates. A caller can therefore distinguish "the model is down"
from "you sent nonsense" without reading prose.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from kai.errors import (
    AdapterUnavailableError,
    BrainError,
    BrainTimeoutError,
    CameraUnavailableError,
    ConfigError,
    DiaryNotFoundError,
    EmergencyStopError,
    EntityNotFoundError,
    EventNotFoundError,
    EventRejectedError,
    ExecutionTimeoutError,
    KaiError,
    MemoryNotFoundError,
    ModelNotFoundError,
    ModuleNotReadyError,
    NodeNotFoundError,
    RateLimitError,
    RunFinishedError,
    RunNotFoundError,
    SkillNotFoundError,
    SpeechError,
    SpeechUnavailableError,
    TaskNotFoundError,
    ToolInputError,
    ToolNotFoundError,
    ToolPermissionError,
    ToolsDisabledError,
    UnknownActionError,
    VisionError,
    VisionUnavailableError,
    VisionUnsupportedError,
    VoiceUnavailableError,
)
from kai.logging import get_logger

log = get_logger(__name__)

# Order matters: the most specific class must come first.
STATUS_MAP: tuple[tuple[type[KaiError], int, str | None], ...] = (
    (
        EmergencyStopError,
        503,
        "Kai is stopped. Release it at POST /governance/resume before anything "
        "can run.",
    ),
    (
        RateLimitError,
        429,
        "Too many tool calls in the last minute. The window is rolling; wait "
        "and retry.",
    ),
    (
        ExecutionTimeoutError,
        504,
        "The tool exceeded its wall clock. Note that it may still be running - "
        "see docs/governance.md.",
    ),
    (
        BrainTimeoutError,
        504,
        "The model did not answer in time. On a narrow PCIe link the first "
        "request after an idle period pays a large model-load cost.",
    ),
    (
        ModelNotFoundError,
        503,
        "The backend is reachable but lacks the configured model. Pull it, or "
        "change KAI_BRAIN_MODEL.",
    ),
    (
        AdapterUnavailableError,
        503,
        "The model backend is unreachable. Is the Ollama container running?",
    ),
    (
        ToolsDisabledError,
        501,
        "Tools are off by default because the backend has no authentication. "
        "See docs/tools.md before enabling them.",
    ),
    (
        ToolPermissionError,
        403,
        "Refused by the tool manager. A confirmation token is single-use and "
        "bound to the exact arguments it was issued for.",
    ),
    (
        SpeechUnavailableError,
        501,
        'Install the speech extra: pip install -e ".[speech]"',
    ),
    (
        VoiceUnavailableError,
        501,
        'Install the voice extra (pip install -e ".[voice]") and put a Piper '
        "voice - the .onnx and its .onnx.json - where KAI_VOICE points. "
        "See docs/speech.md.",
    ),
    (
        VisionUnsupportedError,
        501,
        "Set KAI_VISION_MODEL to a model the backend serves. It will evict "
        "the chat model from VRAM while it runs.",
    ),
    (
        VisionUnavailableError,
        503,
        "The machine serving KAI_VISION_BASE_URL did not answer. Since "
        "2026-09-14 that is a second computer, and it may simply be asleep.",
    ),
    (
        CameraUnavailableError,
        503,
        "Check KAI_CAMERA_DEVICE, ffmpeg, and Kai's read permission "
        "for the video device.",
    ),
    # Ordered after the line above on purpose: this table matches the first
    # entry an error is an instance of, and `VisionUnavailableError` is a
    # `VisionError`. Unreachable is 503; unprocessable is 422.
    (VisionError, 422, None),
    (SpeechError, 422, None),
    # Every other *NotFoundError was mapped and this one was not, so naming a
    # conversation that does not exist came back as a 500 - "we broke" rather
    # than "you asked for something that is not there". Found by Module 30,
    # which is where the difference between those two matters most.
    (MemoryNotFoundError, 404, None),
    (DiaryNotFoundError, 404, None),
    (EntityNotFoundError, 404, None),
    (EventNotFoundError, 404, None),
    (
        EventRejectedError,
        403,
        "Producers must be named in KAI_EVENT_PRODUCERS, which is empty by "
        "default. An inbound door that is open by default is not a door.",
    ),
    (RunNotFoundError, 404, None),
    (TaskNotFoundError, 404, None),
    (SkillNotFoundError, 404, None),
    (
        UnknownActionError,
        422,
        "A task may only name a registered action. See GET /tasks/actions.",
    ),
    (NodeNotFoundError, 404, None),
    (
        RunFinishedError,
        409,
        "A run that is done, blocked or cancelled does not advance again, and "
        "one holding undecided writes must be answered before it resumes.",
    ),
    (ToolNotFoundError, 404, None),
    (ToolInputError, 422, None),
    (ModuleNotReadyError, 501, "That module is specified but not built yet."),
    (ConfigError, 500, "Kai is misconfigured. Check the server's environment."),
    (BrainError, 502, None),
)


def status_for(exc: KaiError) -> tuple[int, str | None]:
    for error_type, status, hint in STATUS_MAP:
        if isinstance(exc, error_type):
            return status, hint
    return 500, None


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(ValueError)
    async def _handle_value_error(request: Request, exc: ValueError) -> JSONResponse:
        """Invalid input that FastAPI's schema could not catch.

        Modules raise plain ValueError for arguments that are well-typed but
        meaningless - summarising a conversation with no turns, storing content
        too short to be worth keeping. That is the client's fault, not the
        server's, so it is a 422 rather than an unhandled 500 with a traceback.
        """
        log.warning("invalid request on %s: %s", request.url.path, type(exc).__name__)
        return JSONResponse(
            status_code=422,
            content={"error": "ValueError", "detail": str(exc)},
        )

    @app.exception_handler(KaiError)
    async def _handle_kai_error(request: Request, exc: KaiError) -> JSONResponse:
        status, hint = status_for(exc)
        # Server-side faults are worth a stack trace; client-visible ones are
        # not, so 5xx logs at error and everything else at warning.
        log.log(
            40 if status >= 500 else 30,
            "%s on %s: %s",
            type(exc).__name__,
            request.url.path,
            exc,
        )
        body = {
            "error": type(exc).__name__,
            "detail": str(exc),
        }
        if hint:
            body["hint"] = hint
        return JSONResponse(status_code=status, content=body)
