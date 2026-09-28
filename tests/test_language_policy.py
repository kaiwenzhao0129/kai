"""Track A: the language policy - detection, the prompt, the hint, the check."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import pytest

from kai.backend.personas import PersonaService
from kai.backend.routes.chat import _last_said
from kai.errors import ConfigError, SpeechError, VoiceUnavailableError
from kai.memory import Memory
from kai.observability.checks import BUILTIN
from kai.observability.models import Verdict
from kai.personality import Personality
from kai.personality.models import NO_MIXING, PersonaPrompt, Profile
from kai.personas import Personas, load_package
from kai.speech.language import has_script, script_language, voice_language
from kai.speech.voice import FallbackSynthesizer, PiperSynthesizer

MANIFEST = """
id = "{id}"
display_name = "{name}"
[language]
default = "{language}"
reply = "{reply}"
[prompt]
system = "You are {name}."
greeting = "Hi."
"""


def _wav(seconds: float) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\0\0" * int(seconds * 16000))
    return buffer.getvalue()


def package(root: Path, pid: str, language: str = "en", reply: str = "follow_user"):
    directory = root / pid
    directory.mkdir(parents=True)
    (directory / "persona.toml").write_text(
        MANIFEST.format(id=pid, name=pid.title(), language=language, reply=reply),
        encoding="utf-8",
    )
    return directory


# -- detection -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Good morning.", "en"),
        ("おはよう。", "ja"),
        ("今日はKaiと話す。", "ja"),
        ("今天天气很好。", "zh"),
        ("123!", "en"),
    ],
)
def test_script_decides(text: str, language: str) -> None:
    assert script_language(text) == language


def test_digits_and_punctuation_say_nothing() -> None:
    assert has_script("123 ?!") is False
    assert has_script("OK") is True


def test_a_piper_voice_knows_its_language() -> None:
    assert voice_language("en_GB-jenny_dioco-medium") == "en"
    assert voice_language("ja_JP-something-low") == "ja"
    assert voice_language("custom") is None
    piper = PiperSynthesizer(Path("/voices/en_GB-jenny_dioco-medium.onnx"))
    assert piper.languages == frozenset({"en"})


# -- the backup voice only says what it can --------------------------------------------


class Down:
    name = "sovits"

    def synthesize(self, text: str) -> bytes:
        raise SpeechError("down")

    def available(self) -> bool:
        return False


class English:
    name = "piper"
    languages = frozenset({"en"})

    def __init__(self) -> None:
        self.said: list[str] = []

    def synthesize(self, text: str) -> bytes:
        self.said.append(text)
        return b"RIFF"

    def available(self) -> bool:
        return True


def test_japanese_is_text_only_when_the_backup_is_english() -> None:
    backup = English()
    both = FallbackSynthesizer(Down(), backup, cooldown_s=0)
    with pytest.raises(VoiceUnavailableError, match="Japanese"):
        both.synthesize("おはよう。")
    assert both.synthesize("Morning.") == b"RIFF"
    assert backup.said == ["Morning."]


# -- the prompt ------------------------------------------------------------------------


def test_every_prompt_forbids_drifting_mid_reply() -> None:
    personality = Personality(Profile(name="Kai", role="a companion"))
    assert NO_MIXING in personality.system_prompt()
    personality.use_persona(PersonaPrompt("rin", "Rin", "You are Rin.", "ja"))
    assert NO_MIXING in personality.system_prompt()


def test_a_fixed_persona_always_answers_in_its_language() -> None:
    personality = Personality(Profile(name="Kai", role="a companion"))
    personality.use_persona(
        PersonaPrompt("rin", "Rin", "You are Rin.", "ja", fixed=True)
    )
    prompt = personality.system_prompt()
    assert "Always answer in Japanese, whatever language the user writes in." in prompt
    assert "answer in theirs" not in prompt


def test_reply_mode_is_read_from_the_package(tmp_path: Path) -> None:
    assert load_package(package(tmp_path, "rin", "ja", "fixed")).fixed is True
    assert load_package(package(tmp_path, "kaede")).fixed is False
    with pytest.raises(ConfigError, match="language.reply"):
        load_package(package(tmp_path, "bad", reply="sometimes"))


# -- the short-clip hint -----------------------------------------------------------


class _Silent:
    def update(self, **_) -> None:
        pass


@pytest.fixture
def service(tmp_path: Path):
    root = tmp_path / "personas"
    package(root, "rin", "ja")
    memory = Memory.in_memory()
    built = PersonaService(
        Personas(root, tmp_path / "active"),
        Personality(Profile(name="Kai", role="a companion")),
        None,
        _Silent(),
        memory,
        "/workspace/personas",
    )
    yield built, memory
    memory.close()


def test_a_long_clip_always_detects(service) -> None:
    svc, _ = service
    assert svc.asr_hint(_wav(3.0), "おはよう") is None


def test_a_short_clip_follows_the_conversation(service) -> None:
    svc, _ = service
    assert svc.asr_hint(_wav(1.0), "おはよう、元気？") == "ja"
    assert svc.asr_hint(_wav(1.0), "Good morning") == "en"


def test_without_history_kai_detects_and_a_persona_hints(service) -> None:
    svc, _ = service
    assert svc.asr_hint(_wav(1.0)) is None
    assert svc.asr_hint(_wav(1.0), "123") is None
    svc.activate("rin")
    assert svc.asr_hint(_wav(1.0)) == "ja"


def test_last_said_is_the_persons_last_line(service) -> None:
    _, memory = service
    conversation = memory.start_conversation().id
    memory.add_turn(conversation, "user", "おはよう")
    memory.add_turn(conversation, "assistant", "Morning!")
    assert _last_said(memory, conversation) == "おはよう"
    assert _last_said(memory, None) is None


# -- language-holds ----------------------------------------------------------------


def _check():
    return next(c for c in BUILTIN if c.name == "language-holds")


def talk(memory: Memory, *pairs: tuple[str, str], persona: str | None = None) -> None:
    conversation = memory.start_conversation().id
    for asked, answered in pairs:
        memory.add_turn(conversation, "user", asked, persona_id=persona)
        memory.add_turn(conversation, "assistant", answered, persona_id=persona)


def test_nothing_to_judge_is_a_skip() -> None:
    memory = Memory.in_memory()
    assert _check().run({"memory": memory}).verdict is Verdict.SKIPPED


def test_answering_in_kind_passes() -> None:
    memory = Memory.in_memory()
    talk(memory, ("おはよう", "おはよう！元気？"), ("How are you?", "Fine, thanks."))
    outcome = _check().run({"memory": memory})
    assert outcome.verdict is Verdict.PASS
    assert "2 of 2" in outcome.observed


def test_one_slip_is_tolerated_two_in_a_row_fail() -> None:
    memory = Memory.in_memory()
    talk(memory, ("おはよう", "Good morning!"), ("元気？", "げんきだよ"))
    assert _check().run({"memory": memory}).verdict is Verdict.PASS
    talk(memory, ("今日は何する？", "Nothing much."), ("本当？", "Really."))
    outcome = _check().run({"memory": memory})
    assert outcome.verdict is Verdict.FAIL
    assert "the last two replies were en" in outcome.observed


def test_a_fixed_persona_is_judged_by_its_own_language(service) -> None:
    svc, memory = service
    rin = svc.personas.root / "rin" / "persona.toml"
    rin.write_text(rin.read_text().replace('reply = "follow_user"', 'reply = "fixed"'))
    svc.personas.scan()
    talk(memory, ("Hello", "こんにちは"), ("How are you?", "元気よ"), persona="rin")
    outcome = _check().run({"memory": memory, "persona": svc})
    assert outcome.verdict is Verdict.PASS


def test_a_kanji_only_line_is_japanese_inside_a_japanese_reply() -> None:
    from kai.speech.voice import SoVITSSynthesizer

    voice = SoVITSSynthesizer("http://x", "en")
    assert voice.language_for("今天天气很好。") == "zh"  # no Japanese yet: Chinese
    voice = SoVITSSynthesizer("http://x", "en")
    assert voice.language_for("そうなの？") == "ja"
    assert voice.language_for("本当？") == "ja"  # carried, not read as Chinese
    assert voice.language_for("Really.") == "en"


def test_a_kanji_only_ask_accepts_a_japanese_reply() -> None:
    memory = Memory.in_memory()
    talk(memory, ("元気？", "げんきだよ"), ("本当？", "うん、本当。"))
    assert _check().run({"memory": memory}).verdict is Verdict.PASS
