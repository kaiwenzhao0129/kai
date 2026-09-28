"""Speech endpoints: listening and, since 2026-09-27, speaking.

Transcription takes a file upload rather than base64 in JSON: a few seconds of
speech is ~100 KB, and base64 would inflate it by a third for no benefit.

Synthesis used to be ruled out here - the speaker was to be a Raspberry Pi
running Piper itself. The Pi was cancelled and the speaker is a browser now, so
`/speech/say` exists: text in, WAV out, one sentence at a time.
"""

from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import Response

from kai.backend.deps import SpeechDep, VoiceDep
from kai.backend.schemas import SayRequest, TranscriptResponse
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
def say(voice: VoiceDep, body: SayRequest) -> Response:
    """A plain `def`, so FastAPI runs it on the threadpool: synthesis is CPU
    work, and on the event loop it would stall every other request - the
    token stream this is speaking, included - for its ~30 ms."""
    audio = voice.say(body.text)
    # no-store: the same sentence said twice is rare, and a cached reply is the
    # last thing a conversation's audio should be.
    headers = {"Cache-Control": "no-store", "X-Kai-Voice": voice.speaking}
    # Once per fallback, to whichever sentence asks first: the page says it
    # before that sentence, so the change of voice is explained as it happens.
    notice = voice.take_notice()
    if notice:
        headers["X-Kai-Voice-Notice"] = notice
    return Response(content=audio, media_type="audio/wav", headers=headers)
