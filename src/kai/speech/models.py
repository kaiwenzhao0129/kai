"""What a transcription is."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Transcript:
    text: str
    language: str | None = None
    duration_s: float | None = None
    """Length of the audio, not of the transcription."""
    latency_s: float | None = None

    @property
    def speedup(self) -> float | None:
        """How many times faster than realtime. Under 1.0 will feel bad."""
        if not self.duration_s or not self.latency_s:
            return None
        return self.duration_s / self.latency_s


@dataclass(frozen=True, slots=True)
class VoiceState:
    """Who is speaking, and whether that is the voice that was configured."""

    engine: str
    """The engine saying her sentences now: `sovits`, `piper`, `unavailable`."""
    degraded: bool
    """The configured engine is failing and a fallback is speaking instead."""
    reason: str | None = None
    since: datetime | None = None
    realtime_factor: float | None = None
    """Seconds of audio per second of work, from the last measurement. Below
    1.0 she cannot keep up with herself: each sentence ends before the next is
    ready."""


@dataclass(frozen=True, slots=True)
class VoiceReference:
    """A GPT-SoVITS reference clip, as the container sees it."""

    path: str
    """Inside the container, e.g. /workspace/personas/rin/voice_ref.wav."""
    text: str
    """Exactly what is said in the clip."""
    language: str
