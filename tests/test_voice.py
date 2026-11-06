"""Voice: the speaking half, and what it does when there is no voice."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from kai.config import load_config
from kai.errors import SpeechError, VoiceUnavailableError
from kai.speech.voice import (
    MAX_SAY_CHARS,
    FallbackSynthesizer,
    NullSynthesizer,
    PiperSynthesizer,
    SoVITSSynthesizer,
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
    assert float(response.headers["x-kai-synthesis-ms"]) >= 0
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


# -- GPT-SoVITS -------------------------------------------------------------------


def test_piper_is_the_default_engine() -> None:
    voice = load_config(environ={}).voice
    assert voice.engine == "piper"
    assert voice.sovits_url == "http://127.0.0.1:9880"
    assert voice.sovits_language == "en"
    assert voice.sovits_temperature == 1.0
    assert voice.sovits_top_p == 1.0
    assert voice.sovits_top_k == 15


def test_sovits_settings_are_read() -> None:
    voice = load_config(
        environ={
            "KAI_VOICE_ENGINE": "SoVITS",
            "KAI_SOVITS_URL": "http://10.0.0.2:9880/",
            "KAI_SOVITS_LANGUAGE": "ja",
            "KAI_SOVITS_TIMEOUT_S": "30",
        }
    ).voice
    assert voice.engine == "sovits"
    assert voice.sovits_url == "http://10.0.0.2:9880"
    assert voice.sovits_language == "ja"
    assert voice.sovits_timeout_s == 30.0


def test_an_unknown_engine_is_a_config_error() -> None:
    from kai.errors import ConfigError

    with pytest.raises(ConfigError, match="KAI_VOICE_ENGINE"):
        load_config(environ={"KAI_VOICE_ENGINE": "espeak"})


class _SoVITS:
    """A stand-in api.py: records what it was asked, answers a WAV or a 400."""

    def __init__(self, status: int = 200) -> None:
        import http.server
        import threading

        self.asked: list[dict] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                import json

                length = int(self.headers["Content-Length"])
                outer.asked.append(json.loads(self.rfile.read(length)))
                body = b"RIFF-sovits" if status == 200 else b'{"message": "no ref"}'
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def sovits():
    server = _SoVITS()
    yield server
    server.close()


def _closed_port_url() -> str:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}"


def test_sovits_sends_the_text_and_its_language(sovits) -> None:
    synth = SoVITSSynthesizer(sovits.url, "en")
    assert synth.available() is True
    assert synth.synthesize("Hello, I am Kai.") == b"RIFF-sovits"
    assert sovits.asked == [
        {
            "text": "Hello, I am Kai.",
            "text_language": "en",
            "temperature": 1.0,
            "top_p": 1.0,
            "top_k": 15,
        }
    ]


def test_sovits_diagnostics_do_not_log_spoken_text(sovits, caplog) -> None:
    spoken = "Synthetic secret phrase for speech diagnostics."
    with caplog.at_level(logging.DEBUG, logger="kai.speech.voice"):
        assert SoVITSSynthesizer(sovits.url).synthesize(spoken) == b"RIFF-sovits"
    assert spoken not in caplog.text


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Morning.", "en"),
        ("こんにちは！また会えて嬉しいです。", "ja"),
        ("カイです。", "ja"),
        ("今天天气很好。", "zh"),
        ("今日は Kai と話す。", "ja"),
    ],
)
def test_each_sentence_is_read_in_its_own_language(text, language) -> None:
    assert SoVITSSynthesizer("http://x", "en").language_for(text) == language


def test_sampling_settings_reach_the_request(sovits) -> None:
    SoVITSSynthesizer(sovits.url, temperature=0.3, top_p=0.5, top_k=4).synthesize(
        "Morning."
    )
    assert sovits.asked[0]["temperature"] == 0.3
    assert sovits.asked[0]["top_p"] == 0.5
    assert sovits.asked[0]["top_k"] == 4


def test_sampling_settings_are_read() -> None:
    voice = load_config(
        environ={
            "KAI_SOVITS_TEMPERATURE": "0.3",
            "KAI_SOVITS_TOP_P": "0.9",
            "KAI_SOVITS_TOP_K": "5",
        }
    ).voice
    assert (voice.sovits_temperature, voice.sovits_top_p, voice.sovits_top_k) == (
        0.3,
        0.9,
        5,
    )


def test_sovits_refusal_is_a_speech_error() -> None:
    server = _SoVITS(status=400)
    try:
        with pytest.raises(SpeechError, match="refused"):
            SoVITSSynthesizer(server.url).synthesize("Morning.")
    finally:
        server.close()


def test_a_stopped_container_is_unavailable_not_a_crash() -> None:
    synth = SoVITSSynthesizer(_closed_port_url(), timeout_s=2)
    assert synth.available() is False
    with pytest.raises(SpeechError, match="unreachable"):
        synth.synthesize("Morning.")


def test_fallback_speaks_when_sovits_is_down() -> None:
    piper = FakeSynthesizer()
    both = FallbackSynthesizer(
        SoVITSSynthesizer(_closed_port_url(), timeout_s=2), piper
    )
    voice = Voice(both)
    assert voice.say("Morning.") == b"RIFFMorning."
    assert voice.available() is True


def test_fallback_rests_the_primary_after_a_failure() -> None:
    class Broken(FakeSynthesizer):
        name = "broken"

        def synthesize(self, text: str) -> bytes:
            self.said.append(text)
            raise SpeechError("down")

    broken, piper = Broken(), FakeSynthesizer()
    both = FallbackSynthesizer(broken, piper, cooldown_s=60)
    both.synthesize("One.")
    both.synthesize("Two.")
    assert broken.said == ["One."]
    assert piper.said == ["One.", "Two."]


def test_sovits_is_used_when_it_answers(sovits) -> None:
    piper = FakeSynthesizer()
    voice = Voice(FallbackSynthesizer(SoVITSSynthesizer(sovits.url), piper))
    assert voice.say("**Morning.**") == b"RIFF-sovits"
    assert piper.said == []
    assert voice.backend.startswith("sovits (127.0.0.1:")
    assert voice.backend.endswith("falls back to fake (test-voice))")


def test_engine_sovits_puts_it_in_front_of_piper(tmp_path) -> None:
    voice = Voice.from_config(
        load_config(
            environ={
                "KAI_VOICE_ENGINE": "sovits",
                "KAI_SOVITS_URL": _closed_port_url(),
                "KAI_VOICE_DIR": str(tmp_path),
            }
        )
    )
    assert voice.backend.startswith("sovits (127.0.0.1:")
    assert "falls back to unavailable" in voice.backend
    assert voice.available() is False
    with pytest.raises(VoiceUnavailableError):
        voice.say("Morning.")
