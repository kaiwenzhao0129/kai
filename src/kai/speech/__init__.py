"""Speech - turning audio into text.

**This module must not contain** AI reasoning, memory, or UI logic. It takes
audio and returns words.

Only the *listening* half lives here. Speaking runs on whichever device has the
speaker - for the Raspberry Pi companion that is Piper, on the Pi, so audio
starts playing without a network round trip. The server never synthesises
anything.

    speech.transcribe(audio_bytes) -> Transcript

Specification: `specs/04-speech.md`
"""

from __future__ import annotations

import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol, runtime_checkable

from kai.config import Config, SpeechConfig
from kai.errors import SpeechError, SpeechUnavailableError
from kai.logging import get_logger
from kai.speech.models import Transcript

__all__ = [
    "Speech",
    "Transcript",
    "Transcriber",
    "WhisperTranscriber",
    "NullTranscriber",
    "NAME",
    "SPEC",
]

NAME = "speech"
SPEC = "specs/04-speech.md"

log = get_logger(__name__)

MAX_AUDIO_BYTES = 25 * 1024 * 1024


@runtime_checkable
class Transcriber(Protocol):
    """A speech-to-text backend. Swappable, like the brain's adapters."""

    name: str

    def transcribe(self, audio: bytes, language: str | None) -> Transcript: ...

    def available(self) -> bool: ...


class NullTranscriber:
    """Used when faster-whisper is not installed.

    It refuses clearly rather than pretending to work, so a host without the
    speech extra fails at the endpoint with an explanation instead of returning
    an empty transcript that looks like silence.
    """

    name = "unavailable"

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        del audio, language
        raise SpeechUnavailableError(
            "speech-to-text is not installed on this host. "
            'Install it with: pip install -e ".[speech]"'
        )

    def available(self) -> bool:
        return False


class WhisperTranscriber:
    """faster-whisper, loaded lazily.

    Lazily because the model is a few hundred megabytes and a backend that
    never transcribes should not pay for it at startup.
    """

    name = "faster-whisper"

    def __init__(self, config: SpeechConfig) -> None:
        self._config = config
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            log.info(
                "loading whisper %s on %s (%s)",
                self._config.model,
                self._config.device,
                self._config.compute_type,
            )
            self._model = WhisperModel(
                self._config.model,
                device=self._config.device,
                compute_type=self._config.compute_type,
            )
        return self._model

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        if not audio:
            raise SpeechError("no audio was supplied")
        if len(audio) > MAX_AUDIO_BYTES:
            raise SpeechError(
                f"audio is {len(audio)} bytes; the limit is {MAX_AUDIO_BYTES}"
            )

        model = self._load()
        started = time.monotonic()

        # faster-whisper decodes from a path. Writing to a temp file rather
        # than holding a decoded array keeps this indifferent to container
        # format - wav, mp3, webm, ogg all work because ffmpeg handles them.
        with NamedTemporaryFile(suffix=".audio", delete=False) as handle:
            handle.write(audio)
            temp_path = Path(handle.name)
        try:
            segments, info = model.transcribe(
                str(temp_path),
                language=language or self._config.language,
                vad_filter=True,
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as exc:
            raise SpeechError(f"could not transcribe the audio: {exc}") from exc
        finally:
            temp_path.unlink(missing_ok=True)

        latency = time.monotonic() - started
        transcript = Transcript(
            text=text,
            language=getattr(info, "language", None),
            duration_s=getattr(info, "duration", None),
            latency_s=latency,
        )
        log.info(
            "transcribed %.1fs of audio in %.2fs (%.1fx realtime): %.60s",
            transcript.duration_s or 0,
            latency,
            transcript.speedup or 0,
            text,
        )
        return transcript

    def available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return False
        return True


class Speech:
    """The listening half of Module 4."""

    def __init__(self, transcriber: Transcriber) -> None:
        self._transcriber = transcriber

    @classmethod
    def from_config(cls, config: Config | SpeechConfig) -> Speech:
        section = config.speech if isinstance(config, Config) else config
        whisper = WhisperTranscriber(section)
        if not whisper.available():
            log.info("faster-whisper not installed; speech will refuse politely")
            return cls(NullTranscriber())
        return cls(whisper)

    @property
    def backend(self) -> str:
        return self._transcriber.name

    def available(self) -> bool:
        return self._transcriber.available()

    def transcribe(self, audio: bytes, language: str | None = None) -> Transcript:
        return self._transcriber.transcribe(audio, language)
