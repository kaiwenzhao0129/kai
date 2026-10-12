"""Module 27: a recording in, an answer out, in one request.

Module 4 decided where the voice chain is cut and the decision stands: the
server listens, the device speaks. So there is nothing here about synthesis,
microphones or voice activity detection - those are the device's, and a test
that asserted otherwise would be asserting the wrong architecture.

What is tested is the box the server actually owns, and the one property that
makes a voice interface usable: **you can see what it heard.**
"""

from __future__ import annotations

import io
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.brain import Brain
from kai.brain.messages import ToolCall
from kai.speech import MAX_AUDIO_BYTES, Speech
from kai.speech.models import Transcript


class _Heard:
    """A transcriber that returns whatever it was told to."""

    def __init__(self, text: str = "prepare for the move", language: str = "en"):
        self.text = text
        self.language = language
        self.available_ = True
        self.seen: list[bytes] = []

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        self.seen.append(audio)
        return Transcript(
            text=self.text,
            language=language or self.language,
            duration_s=1.5,
            latency_s=0.1,
        )

    def available(self) -> bool:
        return self.available_


@pytest.fixture
def heard() -> _Heard:
    return _Heard()


@pytest.fixture
def voice(config, adapter, memory, personality, planner, diary, heard, tmp_path):
    app = create_app(
        config=replace(
            config,
            tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
        speech=Speech(heard),
    )
    with TestClient(app) as client:
        yield client


def _say(client, data: bytes = b"RIFF....", **fields):
    return client.post(
        "/chat/voice",
        files={"audio": ("clip.wav", io.BytesIO(data), "audio/wav")},
        data={k: str(v) for k, v in fields.items()},
    )


# -- one round trip ----------------------------------------------------------


def test_audio_in_answer_out(voice, adapter):
    """Before this, a device had to transcribe and then chat - the stitching
    Module 24 set out to remove and left in place."""
    body = _say(voice).json()

    assert body["text"] == adapter.reply
    assert body["route"] is not None


def test_the_transcript_comes_back(voice, heard):
    """The characteristic failure of a voice interface is a confident answer to
    a question nobody asked. Without this you cannot tell a mis-hearing from a
    wrong answer, and only one of those is fixed by repeating yourself."""
    heard.text = "prepare for the UCSD move"
    body = _say(voice).json()

    assert body["heard"]["text"] == "prepare for the UCSD move"
    assert body["heard"]["language"] == "en"
    assert body["heard"]["duration_s"] == 1.5
    assert body["heard"]["latency_s"] == 0.1


def test_no_audio_comes_back(voice):
    """Speaking runs on whichever device owns the speaker. The server never
    synthesises anything - Module 4's decision, and `device.py` depends on it."""
    response = _say(voice)

    assert response.headers["content-type"].startswith("application/json")
    assert "audio" not in set(response.json())


# -- the same turn as any other ----------------------------------------------


def test_a_voice_turn_is_recorded_in_its_conversation(voice, memory, heard):
    heard.text = "what is a mini PC?"
    conversation = voice.post("/memory/conversations").json()["id"]

    _say(voice, conversation_id=conversation)

    roles = [turn.role for turn in memory.history(conversation, limit=10)]
    assert roles == ["user", "assistant"]


def test_a_plan_proposed_by_voice_belongs_to_the_conversation(
    voice, adapter, planner, heard
):
    """Module 26 attributes long-running work to the conversation it came from.
    A turn that arrived as audio is the same turn, so it gets the same
    attribution - which is the point of routing both through one path."""
    adapter.reply = "1. Book the movers"
    conversation = voice.post("/memory/conversations").json()["id"]
    adapter.tool_calls = (
        ToolCall(name="propose_plan", arguments={"goal": "prepare for the move"}),
    )

    body = _say(voice, conversation_id=conversation, use_tools=True).json()

    plan_id = body["proposed_plan"]["plan_id"]
    assert planner.get(plan_id).conversation_id == conversation


# -- refusing clearly --------------------------------------------------------


def test_a_host_that_cannot_listen_says_so(
    config, adapter, memory, personality, planner, diary, heard, tmp_path
):
    """A deployment with no speech backend is ordinary - the desktop has none -
    and it must keep serving text rather than returning a 500."""
    heard.available_ = False
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
        speech=Speech(heard),
    )
    with TestClient(app) as client:
        response = _say(client)
        assert response.status_code == 501
        assert "text" in response.json()["detail"].lower()

        # And typing still works.
        assert client.post("/chat", json={"prompt": "hello"}).status_code == 200


def test_audio_over_the_limit_is_refused(voice):
    """The same limit `/speech/transcribe` uses, imported rather than repeated:
    two limits that can disagree is one limit and a bug waiting."""
    oversized = b"x" * (MAX_AUDIO_BYTES + 1)

    response = voice.post(
        "/chat/voice",
        files={"audio": ("big.wav", io.BytesIO(oversized), "audio/wav")},
    )

    assert response.status_code == 422


def test_a_clip_within_the_limit_is_accepted(voice):
    assert (
        _say(
            voice,
        ).status_code
        == 200
    )


# -- what did not change -----------------------------------------------------


def test_transcribe_still_returns_only_a_transcript(voice, heard):
    """A dictation client wants the words and no model. It should not be forced
    through one to get them."""
    response = voice.post(
        "/speech/transcribe",
        files={"audio": ("clip.wav", io.BytesIO(b"RIFF"), "audio/wav")},
    )

    body = response.json()
    assert body["text"] == heard.text
    assert "route" not in body


def test_silence_is_answered_calmly_not_with_a_422(voice, heard):
    """Whisper returns an empty string for silence, a cough, or speech it could
    not make out. `ChatRequest` rejects an empty prompt - rightly, everywhere
    else - so without a guard a person who clicks the microphone and says
    nothing gets a 422 surfaced as a failed request. They should get a calm
    reply and see that nothing was heard.

    Found by pushing a silent clip through the live endpoint after voice
    reached the browser: 26 s of real faster-whisper, then a 422."""
    heard.text = ""  # the app transcribes through this same object
    response = _say(voice)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["heard"]["text"] == ""
    assert "catch" in body["text"].lower()
    assert body["model"] == ""  # no model was consulted for an empty turn
