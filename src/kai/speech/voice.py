"""Speaking - turning Kai's words into audio.

The other half of Module 4, and a reversal of its first decision. That module
said the server never synthesises, because the speaker was going to be a
Raspberry Pi that could run Piper itself. The Pi was cancelled on 2026-09-17;
the speaker is now a browser - Venus's kiosk, or a phone on the tailnet - and a
browser has no Piper. So Piper runs here, on the CPU, where it measured 25-32x
realtime and ~30 ms for a short sentence. The 3080 is not touched: it holds the
chat model, and a voice that evicted it would make every reply slower.

    voice.say("Morning.") -> bytes   (a complete 16-bit mono WAV)

The page asks for one sentence at a time while the reply is still streaming, so
Kai starts talking after the first sentence rather than after the last.

**This module must not contain** AI reasoning, memory, or UI logic. It takes
text and returns audio.
"""

from __future__ import annotations

import io
import re
import threading
import time
import wave
from pathlib import Path
from typing import Protocol, runtime_checkable

from kai.config import Config, VoiceConfig
from kai.errors import SpeechError, VoiceUnavailableError
from kai.logging import get_logger

__all__ = [
    "Voice",
    "Synthesizer",
    "PiperSynthesizer",
    "NullSynthesizer",
    "MAX_SAY_CHARS",
    "speakable",
]

log = get_logger(__name__)

MAX_SAY_CHARS = 2000
"""One request is meant to be a sentence or two. Long enough for a paragraph a
client chose not to split, short enough that a mistake cannot tie up the CPU."""


# -- what to say ---------------------------------------------------------------
#
# The model writes for a screen. Read aloud literally, "**really**" is
# "asterisk asterisk really", a URL is thirty seconds of letters, and an emoji
# is either silence or its Unicode name. This turns screen text into speech
# text; it does not try to be clever about anything else.

_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_URL = re.compile(r"https?://\S+")
_EMPHASIS_STAR = re.compile(r"(\*\*|\*|~~)(?=\S)(.+?)(?<=\S)\1")
# Underscores only at word edges: `snake_case_name` is a word, not emphasis.
_EMPHASIS_UNDER = re.compile(r"(?<!\w)(__|_)(?=\S)(.+?)(?<=\S)\1(?!\w)")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_BULLET = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+", re.MULTILINE)
# A stage direction opens a line or a sentence - "*smiles* Morning." - which is
# what tells it apart from "that is *really* fine", where the stars are emphasis.
_STAGE = re.compile(r"(?:^|(?<=[.!?])\s+)\*[^*\n]{1,60}\*", re.MULTILINE)
# Emoji and pictographs, plus the joiners and variation selectors that glue
# them together. Letters in every script are untouched.
_EMOJI = re.compile(
    "[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff‍️⃣]+"
)
_SPACE = re.compile(r"\s+")


def speakable(text: str) -> str:
    """Screen text to speech text: markdown, links, emoji and code removed."""
    text = _CODE_BLOCK.sub(" ", text)
    text = _INLINE_CODE.sub(r"\1", text)
    text = _LINK.sub(r"\1", text)
    text = _URL.sub("a link", text)
    text = _HEADING.sub("", text)
    text = _BULLET.sub("", text)
    # Stage directions - "*smiles*" - before emphasis, which would otherwise
    # unwrap them into a spoken "smiles". The persona forbids them; a model
    # that slips should not be read out doing it.
    text = _STAGE.sub(" ", text)
    text = _EMPHASIS_STAR.sub(r"\2", text)
    text = _EMPHASIS_UNDER.sub(r"\2", text)
    text = _EMOJI.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


# -- who says it ---------------------------------------------------------------


@runtime_checkable
class Synthesizer(Protocol):
    """A text-to-speech backend. Swappable, like the transcriber."""

    name: str

    def synthesize(self, text: str) -> bytes: ...

    def available(self) -> bool: ...


class NullSynthesizer:
    """Used when Piper or the voice file is missing. Refuses with the reason,
    so the page can say "no voice here" instead of playing silence."""

    name = "unavailable"

    def __init__(self, reason: str = "no voice is installed on this host") -> None:
        self._reason = reason

    def synthesize(self, text: str) -> bytes:
        del text
        raise VoiceUnavailableError(self._reason)

    def available(self) -> bool:
        return False


class PiperSynthesizer:
    """Piper on the CPU, loaded lazily.

    Lazily because loading costs ~0.8 s and 60 MB, and a backend that is never
    asked to speak should not pay for it. The lock is for the load only: an
    onnxruntime session is safe to run from several threads.
    """

    name = "piper"

    def __init__(self, model: Path) -> None:
        self._model_path = model
        self._voice = None
        self._lock = threading.Lock()

    @property
    def voice_name(self) -> str:
        return self._model_path.stem

    def _load(self):
        if self._voice is not None:
            return self._voice
        with self._lock:
            if self._voice is None:
                from piper import PiperVoice

                started = time.monotonic()
                # use_cuda=False on purpose, not by default: the 3080 belongs
                # to the chat model, and the CPU is fast enough by 25x.
                self._voice = PiperVoice.load(str(self._model_path), use_cuda=False)
                log.info(
                    "loaded voice %s in %.2fs",
                    self.voice_name,
                    time.monotonic() - started,
                )
        return self._voice

    def synthesize(self, text: str) -> bytes:
        voice = self._load()
        started = time.monotonic()
        buffer = io.BytesIO()
        try:
            with wave.open(buffer, "wb") as wav:
                voice.synthesize_wav(text, wav)
        except Exception as exc:
            raise SpeechError(f"could not synthesise speech: {exc}") from exc
        audio = buffer.getvalue()
        log.debug(
            "spoke %d chars in %.3fs: %.60s",
            len(text),
            time.monotonic() - started,
            text,
        )
        return audio

    def available(self) -> bool:
        try:
            import piper  # noqa: F401
        except ImportError:
            return False
        return (
            self._model_path.is_file()
            and self._model_path.with_suffix(".onnx.json").is_file()
        )


class Voice:
    """Kai's speaking voice."""

    def __init__(self, synthesizer: Synthesizer) -> None:
        self._synthesizer = synthesizer

    @classmethod
    def from_config(cls, config: Config | VoiceConfig) -> Voice:
        section = config.voice if isinstance(config, Config) else config
        if section.model is None:
            return cls(NullSynthesizer("no voice is configured (KAI_VOICE)"))
        piper = PiperSynthesizer(section.model)
        if not piper.available():
            log.info(
                "no voice at %s (or piper-tts is not installed); Kai will be silent",
                section.model,
            )
            return cls(NullSynthesizer(f"no Piper voice at {section.model}"))
        return cls(piper)

    @property
    def backend(self) -> str:
        name = getattr(self._synthesizer, "voice_name", None)
        return f"{self._synthesizer.name} ({name})" if name else self._synthesizer.name

    def available(self) -> bool:
        return self._synthesizer.available()

    def say(self, text: str) -> bytes:
        """A WAV of `text` spoken. Refuses empty or over-long text."""
        if len(text) > MAX_SAY_CHARS:
            raise SpeechError(
                f"text is {len(text)} characters; the limit is {MAX_SAY_CHARS}"
            )
        spoken = speakable(text)
        if not spoken:
            raise SpeechError("nothing to say")
        return self._synthesizer.synthesize(spoken)
