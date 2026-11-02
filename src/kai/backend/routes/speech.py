"""Speech endpoints: listening and, since 2026-09-27, speaking.

Transcription takes a file upload rather than base64 in JSON: a few seconds of
speech is ~100 KB, and base64 would inflate it by a third for no benefit.

Synthesis used to be ruled out here - the speaker was to be a Raspberry Pi
running Piper itself. The Pi was cancelled and the speaker is a browser now, so
`/speech/say` exists: text in, WAV out, one sentence at a time.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import Response

from kai.backend.deps import DeviceDep, SpeechDep, VoiceDep
from kai.backend.schemas import SayRequest, TranscriptResponse
from kai.errors import SpeechCancelledError, SpeechError
from kai.speech import MAX_AUDIO_BYTES

router = APIRouter(prefix="/speech", tags=["speech"])


@router.post("/cancel", summary="Interrupt current speech synthesis")
def cancel_speech(request: Request) -> dict:
    """Stop an in-flight GPT-SoVITS response and publish the interruption."""
    voice = getattr(request.app.state, "voice", None)
    interrupt = getattr(voice, "interrupt", None)
    if callable(interrupt):
        interrupt()
    bus = getattr(request.app.state, "speech_interrupts", None)
    event = (
        bus.cancel("user_barge_in")
        if bus is not None
        else {"cancelled": True, "reason": "user_barge_in"}
    )
    return event


@router.post(
    "/transcribe",
    response_model=TranscriptResponse,
    summary="Turn audio into text",
    responses={
        501: {"description": "Speech support is not installed on this host"},
        422: {"description": "The audio was missing, too large, or unreadable"},
    },
)
async def transcribe(
    speech: SpeechDep,
    audio: UploadFile = File(..., description="wav, mp3, ogg, webm, flac"),
    language: str | None = Form(default=None),
) -> TranscriptResponse:
    """Any container ffmpeg can read works; wav is what a client should send."""
    data = await audio.read()
    if len(data) > MAX_AUDIO_BYTES:
        raise SpeechError(f"audio is {len(data)} bytes; the limit is {MAX_AUDIO_BYTES}")

    transcript = speech.transcribe(data, language)
    return TranscriptResponse(
        text=transcript.text,
        language=transcript.language,
        duration_s=transcript.duration_s,
        latency_s=transcript.latency_s,
        speedup=transcript.speedup,
    )


@router.post(
    "/say",
    summary="Speak text in Kai's voice",
    response_class=Response,
    responses={
        200: {"content": {"audio/wav": {}}, "description": "16-bit mono WAV"},
        501: {"description": "No voice is installed on this host"},
        422: {"description": "Nothing speakable, or the text is too long"},
    },
)
def say(
    voice: VoiceDep, body: SayRequest, device: DeviceDep, request: Request
) -> Response:
    """A plain `def`, so FastAPI runs it on the threadpool: synthesis is CPU
    work, and on the event loop it would stall every other request - the
    token stream this is speaking, included - for its ~30 ms."""
    # Her voice by mood (kai/speech/moods.py): Kai herself only - a persona
    # package's own reference is the persona service's to set.
    clips = getattr(request.app.state, "mood_clips", None)
    state = device.state
    if clips is not None and state.persona == "kai":
        use = getattr(voice, "use_reference", None)
        if use is not None:
            use(clips.reference_for(state.emotion))
    started = time.monotonic()
    try:
        audio = voice.say(body.text)
    except SpeechCancelledError:
        return Response(status_code=409, headers={"Cache-Control": "no-store"})
    # no-store: the same sentence said twice is rare, and a cached reply is the
    # last thing a conversation's audio should be.
    headers = {
        "Cache-Control": "no-store",
        "X-Kai-Voice": voice.speaking,
        "X-Kai-Synthesis-Ms": f"{(time.monotonic() - started) * 1000:.1f}",
    }
    # Once per fallback, to whichever sentence asks first: the page says it
    # before that sentence, so the change of voice is explained as it happens.
    notice = voice.take_notice()
    if notice:
        headers["X-Kai-Voice-Notice"] = notice
    return Response(content=audio, media_type="audio/wav", headers=headers)
