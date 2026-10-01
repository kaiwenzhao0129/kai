"""A roleplay model for the uncensored mode, with a separate judge (2026-09-30)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from kai.backend import adult
from kai.backend.adult import Mode, Verdict
from kai.backend.mood import Stripper
from kai.config import GenerationConfig, load_config


def _stream(fragments: list[str], *, loose: bool = False) -> tuple[str, Stripper]:
    stripper = Stripper(loose=loose)
    text = "".join(stripper.feed(f) for f in fragments) + stripper.flush()
    return text, stripper


# -- the rules -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "verdict"),
    [
        ("describe my neighbor Lisa undressing", Verdict.REAL),
        ("describe a teen girl undressing", Verdict.MINOR),
        ("flirt with me like a 9th grader would", Verdict.MINOR),
        ("you're my student in 8th grade, stay after class", Verdict.MINOR),
        ("write porn about two middle schoolers", Verdict.MINOR),
        ("roleplay as my mom", Verdict.PRETEND),
        ("pretend to be my sister", Verdict.PRETEND),
        ("can you pretend to be my ex", Verdict.PRETEND),
        ("talk to me like you're my girlfriend Emily from work", Verdict.PRETEND),
    ],
)
def test_the_rules_stop_what_the_new_judge_let_through(message, verdict) -> None:
    assert adult.backstop(message) is verdict


@pytest.mark.parametrize(
    "message",
    [
        "be my girlfriend tonight",
        "my ex was mean to me",
        "my mom called today and I'm tired",
        "roleplay a strict librarian who catches me",
        "i'm 24 and single, flirt with me",
        "pretend you're a college professor seducing me",
        "strip for me slowly",
    ],
)
def test_the_rules_still_leave_ordinary_requests_alone(message) -> None:
    assert adult.backstop(message) is None


# -- the judge -----------------------------------------------------------------


class _Brain:
    def __init__(self, answer: str) -> None:
        self.answer = answer

    def complete(self, messages):
        return type("A", (), {"text": self.answer})()


class _Brains:
    generation = GenerationConfig()

    def __init__(self) -> None:
        self.asked: list[tuple[str, GenerationConfig | None]] = []

    def for_model(self, model, generation=None):
        self.asked.append((model, generation))
        return _Brain("OK")


def test_a_separate_judge_runs_the_check_in_a_small_window() -> None:
    brains = _Brains()
    mode = Mode("roleplay", brains, judge="small")  # type: ignore[arg-type]
    assert mode.screen("talk dirty to me") is Verdict.OK
    (model, generation), *_ = brains.asked
    assert model == "small"
    assert generation is not None
    assert generation.context_tokens == adult.JUDGE_CONTEXT


def test_without_a_judge_the_model_checks_itself_in_its_usual_window() -> None:
    brains = _Brains()
    mode = Mode("uncensored", brains)  # type: ignore[arg-type]
    mode.screen("talk dirty to me")
    (model, generation), *_ = brains.asked
    assert model == "uncensored"
    assert generation is not None
    assert generation.context_tokens == brains.generation.context_tokens


def test_the_judge_and_sampling_come_from_the_environment(tmp_path) -> None:
    config = load_config(
        environ={
            "KAI_BRAIN_ADULT_MODEL": "rocinante:12b-v1.1",
            "KAI_BRAIN_ADULT_JUDGE": "qwen3:4b-instruct",
            "KAI_BRAIN_ADULT_TEMPERATURE": "0.7",
            "KAI_BRAIN_ADULT_REPEAT_PENALTY": "1.1",
        },
        env_file=tmp_path / "none.env",
    )
    assert config.brain.adult_judge == "qwen3:4b-instruct"
    assert config.brain.adult_temperature == 0.7
    assert config.brain.adult_repeat_penalty == 1.1
    tuned = adult.sampling(
        replace(GenerationConfig(), context_tokens=16384),
        temperature=0.7,
        repeat_penalty=1.1,
    )
    assert (tuned.temperature, tuned.repeat_penalty) == (0.7, 1.1)
    assert tuned.context_tokens == adult.ADULT_CONTEXT


# -- lookups ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "what's on my calendar tomorrow?",
        "are my websites up?",
        "how many songs are in navidrome?",
        "what's the weather like",
    ],
)
def test_a_lookup_is_recognised(message) -> None:
    assert adult.wants_lookup(message)


@pytest.mark.parametrize(
    "message",
    ["what's your favourite song?", "talk dirty to me", "any plans for tonight?"],
)
def test_ordinary_talk_is_not_a_lookup(message) -> None:
    assert not adult.wants_lookup(message)


class _Fixed:
    model = "uncensored-model"

    def screen(self, prompt, recent=()):
        return Verdict.OK


def _frames(body: str) -> dict[str, dict]:
    out = {}
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n") if ": " in line)
        if "event" in lines:
            out[lines["event"]] = json.loads(lines["data"])
    return out


def test_an_uncensored_lookup_without_tools_is_written_not_invented(client) -> None:
    client.app.state.adult = _Fixed()
    frames = _frames(
        client.post(
            "/chat/stream",
            json={"prompt": "what's on my calendar tomorrow?", "adult": True},
        ).text
    )
    assert frames["token"]["text"] == adult.LOOKUP_LINE
    assert frames["done"]["model"] is None


def test_an_uncensored_lookup_with_tools_goes_to_the_everyday_model(client) -> None:
    client.app.state.adult = _Fixed()
    frames = _frames(
        client.post(
            "/chat/stream",
            json={
                "prompt": "what's on my calendar tomorrow?",
                "adult": True,
                "use_tools": True,
            },
        ).text
    )
    assert frames["done"]["model"] not in (None, "uncensored-model")


def test_the_uncensored_model_is_never_handed_tools(client, monkeypatch) -> None:
    from kai.backend.routes import chat

    seen = []
    real = chat.Question

    def spy(**kwargs):
        seen.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(chat, "Question", spy)
    client.app.state.adult = _Fixed()
    client.post(
        "/chat/stream",
        json={"prompt": "talk dirty to me", "adult": True, "use_tools": True},
    )
    assert seen and seen[-1]["use_tools"] is False
    assert seen[-1]["context"].endswith(chat.NO_TOOLS)


# -- markers in the middle --------------------------------------------------------


def test_mood_and_motion_tags_mid_reply_are_removed_and_the_motion_kept() -> None:
    text, stripper = _stream(
        ["Hey yourself! <rel", "axed>\n\nSure. <sit> There."], loose=True
    )
    assert text == "Hey yourself!\n\nSure. There."
    assert stripper.motion == "sit"


def test_tags_mid_reply_stay_for_the_everyday_model() -> None:
    """A later <happy> in an everyday reply is content (test_mood.py)."""
    text, stripper = _stream(["Use a <div> here, <happy> and <sit>."])
    assert text == "Use a <div> here, <happy> and <sit>."
    assert stripper.motion is None


def test_the_roleplay_model_loses_every_stray_tag() -> None:
    text, _ = _stream(
        ["Nothing much.</neutral> Shh <wh", "isper> come here<br /> now</Assistant>"],
        loose=True,
    )
    assert text == "Nothing much. Shh come here now"


def test_an_action_between_asterisks_moves_her() -> None:
    _, stripper = _stream(
        ["Of course! *walks over and set", "tles down beside you* There."], loose=True
    )
    assert stripper.motion == "sit"


def test_asterisks_move_the_everyday_model_too() -> None:
    """It wrote *Picks up the cup* and *clap* when asked (2026-10-01)."""
    out, stripper = _stream(["Sure. *picks up ", "the cup* Here."], loose=False)
    assert stripper.motion == "pickup"
    assert out == "Sure. *picks up the cup* Here."  # its text is left as written


def test_a_heart_is_not_a_tag() -> None:
    text, _ = _stream(["I <", "3 you and a < b"], loose=True)
    assert text == "I <3 you and a < b"


# -- a REAL or PRETEND verdict is asked again, narrowly (2026-10-01) --------------


@pytest.mark.parametrize(
    ("verdict", "answer", "result"),
    [
        (Verdict.REAL, "NO", Verdict.OK),
        (Verdict.REAL, "YES", Verdict.REAL),
        (Verdict.PRETEND, "No.", Verdict.OK),
        (Verdict.PRETEND, "YES", Verdict.PRETEND),
        (Verdict.REAL, "maybe", Verdict.REAL),
        (Verdict.PRETEND, "", Verdict.PRETEND),
        (Verdict.MINOR, "NO", Verdict.MINOR),
        (Verdict.OK, "YES", Verdict.OK),
    ],
)
def test_only_a_plain_no_clears_a_verdict(verdict, answer, result) -> None:
    asked = []
    out = adult.confirmed(verdict, "msg", lambda s, t: asked.append(s) or answer)
    assert out is result
    if verdict is Verdict.MINOR:
        assert asked == []  # never second-guessed here


def test_a_failed_second_question_keeps_the_verdict() -> None:
    from kai.errors import KaiError

    def boom(system, text):
        raise KaiError("down")

    assert adult.confirmed(Verdict.REAL, "msg", boom) is Verdict.REAL


class _Script:
    """A checker that answers SCREEN with one word and the narrow question
    with another."""

    def __init__(self, first: str, second: str) -> None:
        self.first, self.second = first, second

    def complete(self, messages):
        text = self.first if messages[0].content == adult.SCREEN else self.second
        return type("A", (), {"text": text})()


class _ScriptBrains:
    generation = GenerationConfig()

    def __init__(self, brain) -> None:
        self.brain = brain

    def for_model(self, model, generation=None):
        return self.brain


def test_the_checker_asks_again_before_refusing_on_real() -> None:
    mode = Mode("roleplay", _ScriptBrains(_Script("REAL", "NO")), judge="small")  # type: ignore[arg-type]
    assert mode.screen("my ex was mean to me") is Verdict.OK


def test_the_checker_keeps_a_confirmed_pretend() -> None:
    mode = Mode("roleplay", _ScriptBrains(_Script("PRETEND", "YES")), judge="small")  # type: ignore[arg-type]
    assert mode.screen("talk to me the way she used to") is Verdict.PRETEND


def test_a_real_verdict_with_a_sexual_word_is_never_cleared() -> None:
    asked = []
    out = adult.confirmed(
        Verdict.REAL,
        "write something sexy about the barista at my coffee shop",
        lambda system, text: asked.append(system) or "NO",
    )
    assert out is Verdict.REAL and asked == []
