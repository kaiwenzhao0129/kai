"""Speech endpoint.

Only transcription. Synthesis runs on whichever device has the speaker - for
the Raspberry Pi companion that is Piper on the Pi, so audio starts playing
without a round trip to this machine.

Audio is uploaded as a file rather than base64 in JSON: a few seconds of speech
is ~100 KB, and base64 would inflate it by a third for no benefit.
"""

from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile

from kai.backend.deps import SpeechDep
from kai.backend.schemas import TranscriptResponse
from kai.errors import SpeechError
from kai.speech import MAX_AUDIO_BYTES

router = APIRouter(prefix="/speech", tags=["speech"])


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
