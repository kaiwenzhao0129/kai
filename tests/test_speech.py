"""Speech: the listening half, and what it does when it is not installed."""

from __future__ import annotations

import io

import pytest

from kai.config import load_config
from kai.errors import SpeechError, SpeechUnavailableError
from kai.speech import NullTranscriber, Speech, Transcript


def test_defaults_prefer_the_gpu_with_fallback() -> None:
    """Measured on the host with qwen3:14b resident: base on CUDA is 19x
    realtime for +373 MB VRAM, versus 1.3x on 8 CPU threads. `auto` tries CUDA
    and falls back, so a host without CUDA libraries still works."""
    speech = load_config(environ={}).speech
    assert speech.device == "auto"
    assert speech.model == "small"


def test_cpu_threads_default_is_not_one() -> None:
    """The library default is 1, which measured 0.6x realtime - slower than
    the speech itself, and the reason this setting exists at all."""
    assert load_config(environ={}).speech.cpu_threads == 8


def test_device_can_be_forced() -> None:
    assert load_config(environ={"KAI_SPEECH_DEVICE": "cpu"}).speech.device == "cpu"


def test_language_defaults_to_detection() -> None:
    assert load_config(environ={}).speech.language is None


def test_language_can_be_forced() -> None:
    assert load_config(environ={"KAI_SPEECH_LANGUAGE": "en"}).speech.language == "en"


# -- when it is not installed -------------------------------------------------


def test_missing_backend_refuses_clearly() -> None:
    """Not silently returning empty text, which looks like silence."""
    speech = Speech(NullTranscriber())
    assert speech.available() is False
    with pytest.raises(SpeechUnavailableError, match='pip install -e ".\\[speech\\]"'):
        speech.transcribe(b"audio")


def test_endpoint_returns_501_when_unavailable(client) -> None:
    """`client` injects NullTranscriber, so this holds whether or not
    faster-whisper is installed on the machine running the tests."""
    response = client.post(
        "/speech/transcribe",
        files={"audio": ("clip.wav", io.BytesIO(b"RIFF...."), "audio/wav")},
    )
    assert response.status_code == 501
    assert "speech" in response.json()["hint"].lower()


def test_status_reports_speech(client) -> None:
    body = client.get("/status").json()
    assert body["speech_available"] is False
    assert body["speech_backend"] == "unavailable"


# -- with a backend -----------------------------------------------------------


class FakeTranscriber:
    name = "fake"

    def __init__(self) -> None:
        self.seen: list[bytes] = []
        self.languages: list[str | None] = []

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        if not audio:
            raise SpeechError("no audio was supplied")
        self.seen.append(audio)
        self.languages.append(language)
        return Transcript(
            text="hello Kai", language="en", duration_s=2.0, latency_s=0.4
        )

    def available(self) -> bool:
        return True


@pytest.fixture
def listening(config, adapter, memory, tools, personality, planner):
    from fastapi.testclient import TestClient

    from kai.backend import create_app
    from kai.brain import Brain

    transcriber = FakeTranscriber()
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt=""),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=Speech(transcriber),
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield transcriber, client


def test_transcribe_returns_text_and_timing(listening) -> None:
    _, client = listening
    body = client.post(
        "/speech/transcribe",
        files={"audio": ("clip.wav", io.BytesIO(b"fake audio"), "audio/wav")},
    ).json()
    assert body["text"] == "hello Kai"
    assert body["language"] == "en"
    assert body["speedup"] == 5.0


def test_audio_reaches_the_transcriber_unchanged(listening) -> None:
    transcriber, client = listening
    client.post(
        "/speech/transcribe",
        files={"audio": ("clip.wav", io.BytesIO(b"exact bytes"), "audio/wav")},
    )
    assert transcriber.seen == [b"exact bytes"]


def test_language_is_passed_through(listening) -> None:
    transcriber, client = listening
    client.post(
        "/speech/transcribe",
        files={"audio": ("c.wav", io.BytesIO(b"a"), "audio/wav")},
        data={"language": "zh"},
    )
    assert transcriber.languages == ["zh"]


def test_empty_audio_is_422(listening) -> None:
    _, client = listening
    response = client.post(
        "/speech/transcribe",
        files={"audio": ("c.wav", io.BytesIO(b""), "audio/wav")},
    )
    assert response.status_code == 422


def test_missing_file_is_422(listening) -> None:
    _, client = listening
    assert client.post("/speech/transcribe").status_code == 422


def test_status_reports_a_working_backend(listening) -> None:
    _, client = listening
    body = client.get("/status").json()
    assert body["speech_available"] is True
    assert body["speech_backend"] == "fake"


# -- the metric that matters --------------------------------------------------


def test_speedup_is_none_without_both_numbers() -> None:
    assert Transcript(text="x").speedup is None
    assert Transcript(text="x", duration_s=1.0).speedup is None


def test_speedup_below_one_is_representable() -> None:
    """Slower than realtime is the number worth noticing on a live device."""
    assert Transcript(text="x", duration_s=1.0, latency_s=2.0).speedup == 0.5
