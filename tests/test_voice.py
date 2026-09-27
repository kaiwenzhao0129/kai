"""Voice: the speaking half, and what it does when there is no voice."""

from __future__ import annotations

from pathlib import Path

import pytest

from kai.config import load_config
from kai.errors import SpeechError, VoiceUnavailableError
from kai.speech.voice import (
    MAX_SAY_CHARS,
    NullSynthesizer,
    PiperSynthesizer,
    Voice,
    speakable,
)

# -- configuration --------------------------------------------------------------


def test_default_voice_is_a_name_in_the_voice_dir() -> None:
    voice = load_config(environ={}).voice
    assert (
        voice.model == Path("~/kai/voices/en_GB-jenny_dioco-medium.onnx").expanduser()
    )


def test_voice_dir_and_name_combine() -> None:
    voice = load_config(
        environ={"KAI_VOICE_DIR": "/opt/voices", "KAI_VOICE": "en_US-amy-medium"}
    ).voice
    assert voice.model == Path("/opt/voices/en_US-amy-medium.onnx")


def test_a_path_is_taken_as_is() -> None:
    voice = load_config(environ={"KAI_VOICE": "/srv/x/kai.onnx"}).voice
    assert voice.model == Path("/srv/x/kai.onnx")


def test_a_missing_voice_file_means_silence_not_a_crash(tmp_path) -> None:
    voice = Voice.from_config(load_config(environ={"KAI_VOICE_DIR": str(tmp_path)}))
    assert voice.available() is False
    assert voice.backend == "unavailable"
    with pytest.raises(VoiceUnavailableError, match="no Piper voice"):
        voice.say("Morning.")


def test_a_voice_without_its_json_is_not_available(tmp_path) -> None:
    """Piper needs both files; half a voice must not look like a whole one."""
    (tmp_path / "v.onnx").write_bytes(b"")
    assert PiperSynthesizer(tmp_path / "v.onnx").available() is False


# -- what gets said -------------------------------------------------------------


@pytest.mark.parametrize(
    ("screen", "spoken"),
    [
        ("That is **really** fine.", "That is really fine."),
        ("Use `ls -la` there.", "Use ls -la there."),
        ("See [the docs](https://x.y/z).", "See the docs."),
        ("Go to https://example.com/a?b=c now.", "Go to a link now."),
        ("## Plan\n- one\n- two", "Plan one two"),
        ("1. first\n2) second", "first second"),
        ("*smiles* Morning.", "Morning."),
        ("Fine. *laughs* Go on.", "Fine. Go on."),
        ("That is *really* fine.", "That is really fine."),
        ("Keep it _short_, please.", "Keep it short, please."),
        ("Done 🎉👍🏽 there.", "Done there."),
        ("Here:\n```py\nprint(1)\n```\nthat's it.", "Here: that's it."),
        ("snake_case_name stays", "snake_case_name stays"),
        ("Café, naïve, 你好.", "Café, naïve, 你好."),
    ],
)
def test_screen_text_becomes_speech_text(screen, spoken) -> None:
    assert speakable(screen) == spoken


# -- saying it ------------------------------------------------------------------


class FakeSynthesizer:
    name = "fake"
    voice_name = "test-voice"

    def __init__(self) -> None:
        self.said: list[str] = []

    def synthesize(self, text: str) -> bytes:
        self.said.append(text)
        return b"RIFF" + text.encode()

    def available(self) -> bool:
        return True


def test_say_cleans_the_text_before_the_synthesizer_sees_it() -> None:
    fake = FakeSynthesizer()
    Voice(fake).say("**Morning.** 😊")
    assert fake.said == ["Morning."]


def test_nothing_speakable_is_refused() -> None:
    with pytest.raises(SpeechError, match="nothing to say"):
        Voice(FakeSynthesizer()).say("🎉🎉")


def test_over_long_text_is_refused() -> None:
    with pytest.raises(SpeechError, match="limit"):
        Voice(FakeSynthesizer()).say("a" * (MAX_SAY_CHARS + 1))


def test_backend_names_the_voice() -> None:
    assert Voice(FakeSynthesizer()).backend == "fake (test-voice)"


# -- over HTTP -------------------------------------------------------------------


def test_say_is_501_without_a_voice(client) -> None:
    """The `config` fixture points at an empty voice directory, so this holds
    whether or not Piper is installed on the machine running the tests."""
    response = client.post("/speech/say", json={"text": "Morning."})
    assert response.status_code == 501
    assert "voice" in response.json()["hint"].lower()


def test_status_reports_no_voice(client) -> None:
    body = client.get("/status").json()
    assert body["voice_available"] is False
    assert body["voice_backend"] == "unavailable"


@pytest.fixture
def speaking(config, adapter, memory, tools, personality, planner, speech):
    from fastapi.testclient import TestClient

    from kai.backend import create_app
    from kai.brain import Brain

    fake = FakeSynthesizer()
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt=""),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        voice=Voice(fake),
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield fake, client


def test_say_returns_wav(speaking) -> None:
    fake, client = speaking
    response = client.post("/speech/say", json={"text": "Morning, you."})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b"RIFFMorning, you."
    assert fake.said == ["Morning, you."]


def test_say_empty_text_is_422(speaking) -> None:
    _, client = speaking
    assert client.post("/speech/say", json={"text": ""}).status_code == 422


def test_say_nothing_speakable_is_422(speaking) -> None:
    _, client = speaking
    assert client.post("/speech/say", json={"text": "👍"}).status_code == 422


def test_status_reports_a_voice(speaking) -> None:
    _, client = speaking
    body = client.get("/status").json()
    assert body["voice_available"] is True
    assert body["voice_backend"] == "fake (test-voice)"


def test_null_synthesizer_says_why() -> None:
    with pytest.raises(VoiceUnavailableError, match="because"):
        NullSynthesizer("because").synthesize("x")
