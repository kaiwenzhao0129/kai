"""Module G: which voice is speaking, the notice said once, and the check."""

from __future__ import annotations

import io
import itertools
import wave
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.config import EventsConfig
from kai.errors import SpeechError
from kai.events import Events
from kai.governance import Governor
from kai.observability.checks import BUILTIN, MIN_VOICE_REALTIME
from kai.observability.models import Verdict
from kai.speech.voice import (
    DOWNGRADE_NOTICE,
    EVENT_PRODUCER,
    FallbackSynthesizer,
    NullSynthesizer,
    Voice,
)


def _wav(seconds: float = 1.0, rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"\0\0" * int(seconds * rate))
    return buffer.getvalue()


class Engine:
    """A synthesizer that can be switched off, like a stopped container."""

    def __init__(self, name: str, up: bool = True) -> None:
        self.name = name
        self.up = up
        self.said: list[str] = []

    def synthesize(self, text: str) -> bytes:
        self.said.append(text)
        if not self.up:
            raise SpeechError(f"{self.name} unreachable")
        return _wav()

    def available(self) -> bool:
        return self.up


@pytest.fixture
def engines():
    sovits, piper = Engine("sovits"), Engine("piper")
    # No cooldown: every sentence tries SoVITS again, so each test controls
    # exactly when it fails and when it comes back.
    return sovits, piper, FallbackSynthesizer(sovits, piper, cooldown_s=0)


# -- the state changes, once each ---------------------------------------------------


def test_a_fallback_is_reported_once_however_many_sentences_fail(engines) -> None:
    sovits, piper, both = engines
    seen: list[tuple[bool, str | None]] = []
    both.watch(lambda degraded, reason: seen.append((degraded, reason)))

    sovits.up = False
    for line in ("One.", "Two.", "Three."):
        both.synthesize(line)
    sovits.up = True
    both.synthesize("Four.")
    both.synthesize("Five.")

    assert seen == [(True, "sovits unreachable"), (False, None)]
    assert piper.said == ["One.", "Two.", "Three."]


def test_speaking_names_the_engine_that_said_the_last_sentence(engines) -> None:
    sovits, _, both = engines
    assert both.speaking == "sovits"
    sovits.up = False
    both.synthesize("One.")
    assert both.speaking == "piper"


def test_a_stopped_primary_is_degraded_before_any_sentence_fails(engines) -> None:
    sovits, _, both = engines
    sovits.up = False
    degraded, reason, since = both.state()
    assert degraded is True
    assert "sovits" in (reason or "")
    assert since is None


# -- the notice ---------------------------------------------------------------------


def test_the_notice_is_handed_out_exactly_once(engines) -> None:
    sovits, _, both = engines
    voice = Voice(both)
    assert voice.take_notice() is None

    sovits.up = False
    voice.say("One.")
    voice.say("Two.")
    assert voice.take_notice() == DOWNGRADE_NOTICE
    voice.say("Three.")
    assert voice.take_notice() is None


def test_a_recovery_nobody_heard_about_cancels_the_notice(engines) -> None:
    sovits, _, both = engines
    voice = Voice(both)
    sovits.up = False
    voice.say("One.")
    sovits.up = True
    voice.say("Two.")
    assert voice.take_notice() is None


def test_a_second_fallback_is_announced_again(engines) -> None:
    sovits, _, both = engines
    voice = Voice(both)
    for _ in range(2):
        sovits.up = False
        voice.say("Down.")
        assert voice.take_notice() == DOWNGRADE_NOTICE
        sovits.up = True
        voice.say("Up.")


def test_observers_hear_the_change_with_its_state(engines) -> None:
    sovits, _, both = engines
    voice = Voice(both)
    states = []
    voice.observe(states.append)
    sovits.up = False
    voice.say("One.")
    voice.say("Two.")
    assert [(s.engine, s.degraded) for s in states] == [("piper", True)]


def test_a_failing_observer_does_not_cost_the_sentence(engines) -> None:
    sovits, _, both = engines
    voice = Voice(both)

    def broken(state) -> None:
        raise RuntimeError("observer broke")

    voice.observe(broken)
    sovits.up = False
    assert voice.say("Still said.").startswith(b"RIFF")


# -- health and measurement ---------------------------------------------------------


def test_measure_records_the_realtime_factor(engines) -> None:
    _, _, both = engines
    voice = Voice(both)
    assert voice.health().realtime_factor is None
    state = voice.measure()
    assert state.engine == "sovits"
    assert state.degraded is False
    assert state.realtime_factor is not None
    assert state.realtime_factor > 1.0


def test_health_of_no_voice_is_unavailable() -> None:
    state = Voice(NullSynthesizer()).health()
    assert (state.engine, state.degraded) == ("unavailable", False)


# -- the self-check ---------------------------------------------------------------


def _voice_check():
    return next(c for c in BUILTIN if c.name == "voice-keeps-up")


def test_the_check_passes_a_voice_that_keeps_up(engines) -> None:
    _, _, both = engines
    outcome = _voice_check().run({"voice": Voice(both)})
    assert outcome.verdict is Verdict.PASS
    assert outcome.observed.startswith("sovits at ")


def test_the_check_fails_when_the_fallback_is_speaking(engines) -> None:
    sovits, _, both = engines
    sovits.up = False
    outcome = _voice_check().run({"voice": Voice(both)})
    assert outcome.verdict is Verdict.FAIL
    assert "piper is speaking instead" in outcome.observed


def test_the_check_fails_a_voice_slower_than_realtime(engines, monkeypatch) -> None:
    _, _, both = engines
    voice = Voice(both)
    # Every clock read is 5 s later: start, the fallback's cooldown check, end.
    ticks = itertools.count(0.0, 5.0)  # so 1 s of audio took 10 s
    monkeypatch.setattr("kai.speech.voice.time.monotonic", lambda: next(ticks))
    outcome = _voice_check().run({"voice": voice})
    assert outcome.verdict is Verdict.FAIL
    assert "0.10x realtime" in outcome.observed
    assert MIN_VOICE_REALTIME == 1.0


def test_the_check_skips_a_host_with_no_voice() -> None:
    assert _voice_check().run({}).verdict is Verdict.SKIPPED
    outcome = _voice_check().run({"voice": Voice(NullSynthesizer())})
    assert outcome.verdict is Verdict.SKIPPED


# -- over HTTP, with events ---------------------------------------------------------

OPEN = EventsConfig(producers=frozenset({EVENT_PRODUCER}))


@pytest.fixture
def served(config, adapter, memory, personality, planner, speech, diary, engines):
    from kai.tasks import Tasks

    sovits, piper, both = engines
    governor = Governor.in_memory()
    events = Events.in_memory(config=OPEN, governor=governor)
    tasks = Tasks.in_memory()
    app = create_app(
        config=replace(config, events=OPEN),
        brain=Brain(adapter, system_prompt=""),
        memory=memory,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        governor=governor,
        events=events,
        tasks=tasks,
        voice=Voice(both),
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield sovits, events, client
    events.close()
    tasks.close()
    governor.close()


def test_say_names_the_engine_and_carries_the_notice_once(served) -> None:
    sovits, _, client = served
    first = client.post("/speech/say", json={"text": "Morning."})
    assert first.headers["x-kai-voice"] == "sovits"
    assert "x-kai-voice-notice" not in first.headers

    sovits.up = False
    down = client.post("/speech/say", json={"text": "Still here."})
    again = client.post("/speech/say", json={"text": "And again."})
    assert down.headers["x-kai-voice"] == "piper"
    assert down.headers["x-kai-voice-notice"] == DOWNGRADE_NOTICE
    assert "x-kai-voice-notice" not in again.headers


def test_a_fallback_and_a_recovery_are_recorded_as_events(served) -> None:
    sovits, events, client = served
    sovits.up = False
    client.post("/speech/say", json={"text": "One."})
    client.post("/speech/say", json={"text": "Two."})
    sovits.up = True
    client.post("/speech/say", json={"text": "Three."})

    kinds = [e.kind for e in events.list(producer=EVENT_PRODUCER)]
    assert sorted(kinds) == ["voice.degraded", "voice.recovered"]


def test_status_reports_voice_health(served) -> None:
    sovits, _, client = served
    health = client.get("/status").json()["voice_health"]
    assert health["engine"] == "sovits"
    assert health["degraded"] is False

    sovits.up = False
    client.post("/speech/say", json={"text": "One."})
    health = client.get("/status").json()["voice_health"]
    assert (health["engine"], health["degraded"]) == ("piper", True)
