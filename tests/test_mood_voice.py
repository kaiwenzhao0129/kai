"""Her voice by mood: a recorded clip per emotion, or the default (2026-09-29)."""

from __future__ import annotations

from pathlib import Path

from kai.speech.moods import MoodClips


def _clips(tmp_path: Path) -> MoodClips:
    (tmp_path / "sad.wav").write_bytes(b"RIFF")
    (tmp_path / "sad.txt").write_text(
        "そうなんだ…ちょっと寂しいね。\n", encoding="utf-8"
    )
    (tmp_path / "happy.wav").write_bytes(b"RIFF")
    (tmp_path / "happy.txt").write_text("It's a good day.", encoding="utf-8")
    (tmp_path / "happy.lang").write_text("en\n", encoding="utf-8")
    (tmp_path / "angry.wav").write_bytes(b"RIFF")  # no transcript: unusable
    return MoodClips(tmp_path, "/workspace/data/moods/")


def test_a_recorded_mood_speaks_from_its_clip(tmp_path) -> None:
    ref = _clips(tmp_path).reference_for("sad")
    assert ref is not None
    assert ref.path == "/workspace/data/moods/sad.wav"
    assert ref.text == "そうなんだ…ちょっと寂しいね。"
    assert ref.language == "ja"
    assert _clips(tmp_path).reference_for("happy").language == "en"


def test_everything_else_keeps_the_default_voice(tmp_path) -> None:
    clips = _clips(tmp_path)
    for emotion in ("angry", "neutral", None, "", "../ref/reference"):
        assert clips.reference_for(emotion) is None
    assert MoodClips(None, "/x").reference_for("sad") is None
    assert MoodClips(tmp_path / "missing", "/x").reference_for("sad") is None
    assert clips.available() == ["happy", "sad"]


def test_unreadable_or_empty_transcripts_use_default_and_are_not_available(tmp_path):
    clips = _clips(tmp_path)
    (tmp_path / "sad.txt").write_bytes(b"\xff\xfe")
    (tmp_path / "happy.txt").write_text("  ", encoding="utf-8")
    assert clips.reference_for("sad") is None
    assert clips.reference_for("happy") is None
    assert clips.available() == []


class _Voice:
    speaking = "fake"

    def __init__(self) -> None:
        self.references: list = []

    def use_reference(self, reference) -> None:
        self.references.append(reference)

    def say(self, text: str) -> bytes:
        return b"RIFF...."

    def take_notice(self):
        return None


def test_the_route_picks_the_clip_for_how_she_feels(client, tmp_path) -> None:
    voice = _Voice()
    client.app.state.voice = voice
    client.app.state.mood_clips = _clips(tmp_path)
    device = client.app.state.device

    device.update(emotion="sad")
    assert client.post("/speech/say", json={"text": "Oh."}).status_code == 200
    assert voice.references[-1].path.endswith("/sad.wav")

    device.update(emotion="neutral")
    client.post("/speech/say", json={"text": "Hm."})
    assert voice.references[-1] is None  # back to the default reference


def test_mood_does_not_replace_a_personas_voice(client, tmp_path):
    voice = _Voice()
    client.app.state.voice = voice
    client.app.state.mood_clips = _clips(tmp_path)
    client.app.state.device.update(persona="guest", emotion="sad")
    assert client.post("/speech/say", json={"text": "Oh."}).status_code == 200
    assert voice.references == []
