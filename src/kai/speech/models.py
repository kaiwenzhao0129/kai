"""What a transcription is."""

from __future__ import annotations

from dataclasses import dataclass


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
