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

Since 2026-09-28 there is a second engine: GPT-SoVITS, a voice cloned from a
reference clip, served by its own container on Venus (`~/kai/sovits`). It does
not fit on the 3080 beside the chat model, so it runs on the CPU at ~1.2x
realtime - a sentence takes about as long to make as to say. `KAI_VOICE_ENGINE=
sovits` puts it in front of Piper, which stays loaded behind it: if the
container is stopped or fails, the sentence is said by Piper instead.

**This module must not contain** AI reasoning, memory, or UI logic. It takes
text and returns audio.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import re
import socket
import threading
import time
import wave
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, runtime_checkable
from urllib.parse import urlsplit

from kai.config import Config, VoiceConfig
from kai.errors import SpeechCancelledError, SpeechError, VoiceUnavailableError
from kai.logging import get_logger
from kai.speech.language import NAMES, ambiguous_cjk, script_language, voice_language
from kai.speech.models import VoiceReference, VoiceState

__all__ = [
    "Voice",
    "Synthesizer",
    "PiperSynthesizer",
    "SoVITSSynthesizer",
    "FallbackSynthesizer",
    "NullSynthesizer",
    "MAX_SAY_CHARS",
    "DIAGNOSTIC_LINE",
    "DOWNGRADE_NOTICE",
    "EVENT_PRODUCER",
    "speakable",
]

log = get_logger(__name__)

MAX_SAY_CHARS = 2000
"""One request is meant to be a sentence or two. Long enough for a paragraph a
client chose not to split, short enough that a mistake cannot tie up the CPU."""

DIAGNOSTIC_LINE = "Checking that my voice still sounds like me."
"""What the half-hourly `voice` self-check says, to time it. Long enough that
the fixed cost of a request does not dominate the measurement."""

DOWNGRADE_NOTICE = (
    "My usual voice isn't available right now, so I'm speaking with my backup one."
)
"""Said once when the configured engine starts failing - not once a turn. ASCII
on purpose: it travels to the page in a response header."""

EVENT_PRODUCER = "kai-voice"
"""The producer name the voice's fallback and recovery events are recorded
under. `KAI_EVENT_PRODUCERS` must name it, as it must any producer."""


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

    @property
    def languages(self) -> frozenset[str] | None:
        """What this voice can say. A Piper voice is one language: jenny_dioco
        reads Japanese as English phonemes, which is gibberish in Kai's mouth."""
        language = voice_language(self.voice_name)
        return frozenset({language}) if language else None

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


class SoVITSSynthesizer:
    """GPT-SoVITS's `api.py`, over HTTP.

    The container holds the reference clip, its transcript and its language
    (`start-api.sh` passes them as api.py's defaults), so a request is just the
    text and the language of the text. One request at a time: api.py makes one
    sentence at a time anyway, and queueing here keeps the order the page asked
    in and keeps each request's timeout about that request, not the queue.
    """

    name = "sovits"

    def __init__(
        self,
        url: str,
        language: str = "en",
        timeout_s: float = 90.0,
        *,
        temperature: float = 1.0,
        top_p: float = 1.0,
        top_k: int = 15,
    ) -> None:
        self._url = url.rstrip("/")
        self._language = language
        self._timeout_s = timeout_s
        self._sampling = {"temperature": temperature, "top_p": top_p, "top_k": top_k}
        self._lock = threading.Lock()
        self._active_lock = threading.Lock()
        self._active_connection: http.client.HTTPConnection | None = None
        self._cancel_revision = 0
        self._reference: VoiceReference | None = None
        self._recent_cjk: str | None = None

    def use_reference(self, reference: VoiceReference | None) -> None:
        """Speak as `reference` from the next sentence; None is the container's
        default clip. Per request, so nothing reloads - the persona switch."""
        self._reference = reference

    def language_for(self, text: str) -> str:
        """The language to read `text` in. Kai answers in whatever language she
        was spoken to, and English phonemes for a Japanese sentence came out as
        noise (2026-09-28). Kana means Japanese - api.py's `ja` mode also reads
        any English words inside it; Han characters with no kana, Chinese;
        anything else, the configured language."""
        language = script_language(text, self._language)
        if language == "zh" and ambiguous_cjk(text) and self._recent_cjk == "ja":
            # 「元気？」 in the middle of a Japanese reply is Japanese: read with
            # Chinese phonemes it is a different word. Carry the reply's language.
            return "ja"
        if language in ("ja", "zh"):
            self._recent_cjk = language
        return language

    @property
    def voice_name(self) -> str:
        return urlsplit(self._url).netloc or self._url

    def synthesize(self, text: str) -> bytes:
        with self._active_lock:
            revision = self._cancel_revision
        payload: dict[str, object] = {
            "text": text,
            "text_language": self.language_for(text),
            **self._sampling,
        }
        reference = self._reference
        if reference is not None:
            payload |= {
                "refer_wav_path": reference.path,
                "prompt_text": reference.text,
                "prompt_language": reference.language,
            }
        body = json.dumps(payload).encode()
        parts = urlsplit(self._url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise SpeechError("GPT-SoVITS URL must use HTTP or HTTPS")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        connection_type = (
            http.client.HTTPSConnection
            if parts.scheme == "https"
            else http.client.HTTPConnection
        )
        connection = connection_type(parts.hostname, port, timeout=self._timeout_s)
        path = (parts.path.rstrip("/") + "/") or "/"
        if parts.query:
            path += "?" + parts.query
        with self._lock:
            started = time.monotonic()
            with self._active_lock:
                self._active_connection = connection
                cancelled = revision != self._cancel_revision
            if cancelled:
                connection.close()
                raise SpeechCancelledError("GPT-SoVITS synthesis interrupted")
            try:
                connection.request(
                    "POST",
                    path,
                    body=body,
                    headers={"Content-Type": "application/json"},
                )
                reply = connection.getresponse()
                if reply.status >= 400:
                    detail = reply.read(200).decode("utf-8", "replace")
                    raise SpeechError(f"GPT-SoVITS refused ({reply.status}): {detail}")
                with self._active_lock:
                    cancelled = revision != self._cancel_revision
                if cancelled:
                    raise SpeechCancelledError("GPT-SoVITS synthesis interrupted")
                audio = reply.read()
            except SpeechCancelledError:
                raise
            except SpeechError:
                raise
            except (OSError, TimeoutError, http.client.HTTPException) as exc:
                with self._active_lock:
                    cancelled = revision != self._cancel_revision
                if cancelled:
                    raise SpeechCancelledError(
                        "GPT-SoVITS synthesis interrupted"
                    ) from exc
                raise SpeechError(f"GPT-SoVITS unreachable: {exc}") from exc
            finally:
                connection.close()
                with self._active_lock:
                    if self._active_connection is connection:
                        self._active_connection = None
        with self._active_lock:
            if revision != self._cancel_revision:
                raise SpeechCancelledError("GPT-SoVITS synthesis interrupted")
        if not audio.startswith(b"RIFF"):
            raise SpeechError("GPT-SoVITS answered with something that is not a WAV")
        log.debug(
            "sovits spoke %d chars in %.2fs: %.60s",
            len(text),
            time.monotonic() - started,
            text,
        )
        return audio

    def cancel(self) -> None:
        """Close the active synthesis response and invalidate its result."""
        with self._active_lock:
            self._cancel_revision += 1
            connection = self._active_connection
            self._active_connection = None
        if connection is not None:
            with contextlib.suppress(OSError):
                connection.close()

    def available(self) -> bool:
        """Is anything listening? A connect, not a synthesis: this is asked on
        every `/status`, and a test sentence would cost a second of CPU."""
        parts = urlsplit(self._url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            with socket.create_connection((parts.hostname or "", port), timeout=0.5):
                return True
        except OSError:
            return False


class FallbackSynthesizer:
    """One engine in front of another: GPT-SoVITS, with Piper behind it.

    A failed sentence is said by the fallback rather than not at all - one line
    in a different voice is better than a reply she mouths in silence. After a
    failure the primary is skipped for `cooldown_s`, so a stopped container
    costs one refused connection, not one per sentence.
    """

    def __init__(
        self, primary: Synthesizer, fallback: Synthesizer, cooldown_s: float = 30.0
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._cooldown_s = cooldown_s
        self._resting_until = 0.0
        self.name = primary.name
        self._since: datetime | None = None
        self._reason: str | None = None
        self._state_lock = threading.Lock()
        self._watchers: list[Callable[[bool, str | None], None]] = []

    def use_reference(self, reference: VoiceReference | None) -> None:
        use = getattr(self._primary, "use_reference", None)
        if callable(use):
            use(reference)

    def cancel(self) -> None:
        cancel = getattr(self._primary, "cancel", None)
        if callable(cancel):
            cancel()

    def watch(self, callback: Callable[[bool, str | None], None]) -> None:
        """Be told when the primary starts failing, and when it answers again.

        Once per change, not once per sentence: a stopped container fails every
        sentence for as long as it is stopped, and a watcher that announces
        each one would say the same thing all through the reply.
        """
        self._watchers.append(callback)

    @property
    def speaking(self) -> str:
        """The engine that said the last sentence."""
        return self._fallback.name if self._since is not None else self._primary.name

    def state(self) -> tuple[bool, str | None, datetime | None]:
        """(degraded, reason, since). A primary that is not listening counts
        as degraded before any sentence has failed on it, so `/status` does not
        claim the configured voice while nothing would answer it."""
        with self._state_lock:
            since, reason = self._since, self._reason
        if since is None and not self._primary.available():
            return True, f"{self._primary.name} is not answering", None
        return since is not None, reason, since

    def _change(self, degraded: bool, reason: str | None) -> None:
        with self._state_lock:
            if degraded == (self._since is not None):
                return
            self._since = datetime.now(UTC) if degraded else None
            self._reason = reason if degraded else None
        for watcher in self._watchers:
            try:
                watcher(degraded, reason)
            except Exception:  # noqa: BLE001 - a watcher must not cost a sentence
                log.exception("voice watcher failed")

    @property
    def voice_name(self) -> str:
        primary = getattr(self._primary, "voice_name", None) or self._primary.name
        return f"{primary}, falls back to {_label(self._fallback)}"

    def synthesize(self, text: str) -> bytes:
        if time.monotonic() >= self._resting_until:
            try:
                audio = self._primary.synthesize(text)
            except SpeechCancelledError:
                raise
            except SpeechError as exc:
                self._resting_until = time.monotonic() + self._cooldown_s
                log.warning(
                    "%s failed, using %s for %.0fs: %s",
                    self._primary.name,
                    self._fallback.name,
                    self._cooldown_s,
                    exc,
                )
                self._change(True, str(exc))
            else:
                self._change(False, None)
                return audio
        # A backup voice that cannot speak this sentence's language is worse
        # than none: jenny_dioco reading 「おはよう」 is noise. Refuse, and the
        # page shows the sentence as text only.
        speaks = getattr(self._fallback, "languages", None)
        language = script_language(text)
        if speaks and language not in speaks:
            raise VoiceUnavailableError(
                f"no backup voice speaks {NAMES.get(language, language)}; "
                "this sentence is text only until the main voice is back"
            )
        return self._fallback.synthesize(text)

    def available(self) -> bool:
        return self._primary.available() or self._fallback.available()


def _label(synthesizer: Synthesizer) -> str:
    name = getattr(synthesizer, "voice_name", None)
    return f"{synthesizer.name} ({name})" if name else synthesizer.name


def _wav_seconds(audio: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(audio)) as wav:
            return wav.getnframes() / wav.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError):
        return None


class Voice:
    """Kai's speaking voice."""

    def __init__(self, synthesizer: Synthesizer) -> None:
        self._synthesizer = synthesizer
        self._observers: list[Callable[[VoiceState], None]] = []
        self._notice: str | None = None
        self._notice_lock = threading.Lock()
        self._realtime: float | None = None
        watch = getattr(synthesizer, "watch", None)
        if callable(watch):
            watch(self._changed)

    def use_reference(self, reference: VoiceReference | None) -> None:
        """The persona's reference clip, for engines that clone. Piper has one
        voice per model file, so it ignores this and keeps speaking as itself."""
        use = getattr(self._synthesizer, "use_reference", None)
        if callable(use):
            use(reference)

    def observe(self, callback: Callable[[VoiceState], None]) -> None:
        """Be told when her voice falls back or comes back. The backend records
        these as events; this module does not know events exist."""
        self._observers.append(callback)

    def _changed(self, degraded: bool, reason: str | None) -> None:
        with self._notice_lock:
            # Set on the way down, cleared on the way up: a voice that recovers
            # before anyone hears from it has nothing left to announce.
            self._notice = DOWNGRADE_NOTICE if degraded else None
        state = self.health()
        for observer in self._observers:
            try:
                observer(state)
            except Exception:  # noqa: BLE001 - an observer must not cost a sentence
                log.exception("voice observer failed")

    def take_notice(self) -> str | None:
        """The downgrade announcement, handed out exactly once.

        Whoever asks first gets it and nobody gets it again, so she says it
        once per fallback however many sentences, turns or pages follow. The
        half-hourly check does not ask: a notice found at 3 a.m. should be said
        to the next person who hears her, not to an empty room.
        """
        with self._notice_lock:
            notice, self._notice = self._notice, None
        return notice

    @property
    def speaking(self) -> str:
        """The engine that said the last sentence. Cheap: no probe."""
        return str(getattr(self._synthesizer, "speaking", self._synthesizer.name))

    def health(self) -> VoiceState:
        """Which engine is speaking, whether it is the configured one, and how
        fast it was last measured."""
        synthesizer = self._synthesizer
        state = getattr(synthesizer, "state", None)
        degraded, reason, since = state() if callable(state) else (False, None, None)
        engine = self.speaking if synthesizer.available() else "unavailable"
        return VoiceState(
            engine=engine,
            degraded=degraded,
            reason=reason,
            since=since,
            realtime_factor=self._realtime,
        )

    def measure(self, text: str = DIAGNOSTIC_LINE) -> VoiceState:
        """Say `text`, time it, and remember how many times realtime it ran."""
        started = time.monotonic()
        audio = self.say(text)
        took = time.monotonic() - started
        seconds = _wav_seconds(audio)
        self._realtime = seconds / took if seconds and took > 0 else None
        return self.health()

    @classmethod
    def from_config(cls, config: Config | VoiceConfig) -> Voice:
        section = config.voice if isinstance(config, Config) else config
        piper = cls._piper(section)
        if section.engine != "sovits":
            return cls(piper)
        sovits = SoVITSSynthesizer(
            section.sovits_url,
            section.sovits_language,
            section.sovits_timeout_s,
            temperature=section.sovits_temperature,
            top_p=section.sovits_top_p,
            top_k=section.sovits_top_k,
        )
        return cls(FallbackSynthesizer(sovits, piper))

    @staticmethod
    def _piper(section: VoiceConfig) -> Synthesizer:
        if section.model is None:
            return NullSynthesizer("no voice is configured (KAI_VOICE)")
        piper = PiperSynthesizer(section.model)
        if not piper.available():
            log.info(
                "no voice at %s (or piper-tts is not installed); Kai will be silent",
                section.model,
            )
            return NullSynthesizer(f"no Piper voice at {section.model}")
        return piper

    @property
    def backend(self) -> str:
        return _label(self._synthesizer)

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

    def interrupt(self) -> None:
        """Interrupt the active voice engine when a new user turn begins."""
        cancel = getattr(self._synthesizer, "cancel", None)
        if callable(cancel):
            cancel()
