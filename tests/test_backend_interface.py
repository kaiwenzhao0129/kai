"""Module 24: one door, and every caller coming through it.

Module 22 connected the router to two callers and said so. The rest went to
whatever `Config.brain` named, which meant the same question - *which model
should answer this?* - had a different answer depending on which door you came
in by. Most of what follows checks that each caller now names what sort of work
it is, because that is the whole of what a caller is supposed to decide.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from kai.backend.interface import Interface, Question
from kai.backend.routing import BrainProvider, Selector
from kai.brain import Brain
from kai.brain.adapters.echo import EchoAdapter
from kai.errors import SpeechUnavailableError, VisionUnsupportedError
from kai.router import TaskKind

REPO = pathlib.Path(__file__).resolve().parents[1]
"""The repository root, found from this file rather than from the working
directory. A suite that only passes when pytest is invoked from one place is a
weaker guarantee than it looks - and the failure is confusing, because the test
that breaks is about source code rather than about paths."""


@pytest.fixture
def interface(config) -> Interface:
    """An interface with no router, so everything falls back to the configured
    brain. Enough to observe what a caller *asks for*, which is the subject."""
    brain = Brain(EchoAdapter(model="configured"), system_prompt="SYS")
    return Interface(Selector(None, BrainProvider(config, brain)))


# -- what a caller states ----------------------------------------------------


def test_a_chat_message_is_classified_not_declared():
    """`kind=None` means "decide from the text" - what a chat message wants and
    what an internal caller never wants, because it already knows."""
    assert Question(prompt="what is a mini PC?").task().kind is TaskKind.CHAT
    assert Question(prompt="write a function to sort").task().kind is TaskKind.CODING


def test_a_stated_kind_is_never_second_guessed():
    """A summariser handed a prompt full of code is still summarising."""
    question = Question(prompt="```py\nx=1\n```", kind=TaskKind.CLASSIFICATION)
    assert question.task().kind is TaskKind.CLASSIFICATION


def _kinds_asked_for(monkeypatch) -> list[TaskKind]:
    asked: list[TaskKind] = []

    def record(self, prompt, *, kind, system=None):
        asked.append(kind)
        return "answered"

    monkeypatch.setattr(Interface, "text", record)
    return asked


def test_summarising_a_conversation_asks_for_classification(client, monkeypatch):
    """Short, structured, frequent - `prefer_small=True` in Module 12's rules,
    wanting the smallest model that can do it rather than the largest configured.
    """
    asked = _kinds_asked_for(monkeypatch)
    conversation = client.post("/memory/conversations").json()["id"]
    client.post("/memory/conversations/1/turns", json={"role": "user", "content": "hi"})

    client.post(
        "/memory/summarise",
        json={"conversation_id": conversation, "subject": "test"},
    )

    assert asked == [TaskKind.CLASSIFICATION]


def test_drafting_a_plan_asks_for_reasoning(client, monkeypatch):
    """The opposite end of the same table. Both used to go to the same model."""
    asked = _kinds_asked_for(monkeypatch)

    client.post("/plans", json={"goal": "tidy the media library"})

    assert asked == [TaskKind.REASONING]


def test_the_orchestrator_drafts_and_steps_through_the_same_door(config, monkeypatch):
    """It used to route its steps and not its drafting, in one class."""
    from kai.backend.orchestrator import Orchestrator

    asked = _kinds_asked_for(monkeypatch)
    brain = Brain(EchoAdapter(model="configured"), system_prompt="SYS")
    interface = Interface(Selector(None, BrainProvider(config, brain)))
    from kai.orchestrator import Runs
    from kai.planner import Planner

    planner, runs = Planner.in_memory(), Runs.in_memory()
    try:
        Orchestrator(brain, None, planner, runs, interface=interface).start("a goal")
    finally:
        planner.close()
        runs.close()

    assert asked == [TaskKind.REASONING]


# -- other ways in -----------------------------------------------------------


class _Speech:
    def __init__(self, text: str = "spoken words", available: bool = True) -> None:
        self._text = text
        self._available = available

    def available(self) -> bool:
        return self._available

    def transcribe(self, audio, language):
        return type("T", (), {"text": self._text})()


class _Vision:
    def __init__(self, available: bool = True) -> None:
        self._available = available

    @property
    def available(self) -> bool:
        # A property, because the real `Vision.available` is one. As a method it
        # made `interface.see` calling it as a function look correct, and the
        # bug survived until a fake that matched the real class found it.
        return self._available

    def accept(self, data, source=""):
        return data

    def describe(self, image, detail=None, prompt=None):
        # Same signature as the real `Vision.describe`, prompt override
        # included. A fake that accepts less than the real thing turns a
        # correct call into a test failure, which is what happened here.
        self.asked = prompt
        return type("D", (), {"text": "a cat on a table"})()


def test_audio_becomes_words_and_follows_the_same_path(config):
    brain = Brain(EchoAdapter(model="configured"), system_prompt="SYS")
    interface = Interface(
        Selector(None, BrainProvider(config, brain)), speech=_Speech()
    )

    assert interface.from_audio(b"...") == "spoken words"


def test_an_image_becomes_words_and_follows_the_same_path(config):
    brain = Brain(EchoAdapter(model="configured"), system_prompt="SYS")
    interface = Interface(
        Selector(None, BrainProvider(config, brain)), vision=_Vision()
    )

    assert interface.from_image(b"...") == "a cat on a table"


def test_audio_with_nothing_to_listen_refuses_clearly(interface):
    """A deployment with no speech backend is ordinary - the desktop has none -
    and it must keep serving text rather than failing somewhere further down
    with a message about a model."""
    with pytest.raises(SpeechUnavailableError, match="send text instead"):
        interface.from_audio(b"...")


def test_an_image_with_nothing_to_see_refuses_clearly(config):
    interface = Interface(
        Selector(None, BrainProvider(config, Brain(EchoAdapter(model="m")))),
        vision=_Vision(available=False),
    )
    with pytest.raises(VisionUnsupportedError, match="describe it in text"):
        interface.from_image(b"...")


# -- the answer says where it came from ---------------------------------------


def test_every_answer_reports_which_model_and_why(interface):
    """Until this module, only the chat route could say. A summary or a diary
    entry came back with no way to find out at all."""
    answer = interface.answer(Question(prompt="hello", kind=TaskKind.CHAT))

    assert answer.route["model"] == "configured"
    assert answer.route["fell_back"] is True
    assert answer.route["reason"]


# -- the deliberate exception -------------------------------------------------


def test_the_self_check_still_asks_the_configured_brain():
    """Not an oversight.

    The self-check exists to answer "is the thing named in the configuration
    actually working". Routing it would let it pass by reaching some other
    model, which would make a green check mean something else entirely - and the
    check would then be unable to fail for the one reason it was written for.
    """
    source = (REPO / "src/kai/observability/checks.py").read_text(encoding="utf-8")
    assert "brain.ask(" in source
    assert "interface" not in source.lower()


def test_no_new_unrouted_caller_appears():
    """A guard, with its exceptions named rather than hidden.

    Every `.ask(` left in the backend is either the self-check or a fallback
    branch taken only when no interface was supplied - which is how an
    orchestrator or a nightly pass built the old way still behaves the old way.
    A new one that is neither should fail here and be argued for.

    Parsed rather than grepped: this file and `interface.py` both discuss
    `brain.ask` in prose, and a guard that cannot tell a sentence from a call is
    a guard that gets deleted the first time it cries wolf.
    """
    allowed = {
        # The deliberate exception, above: it must ask what the config named.
        "src/kai/observability/checks.py",
        # `if self._interface is None:` - preserves pre-Module-24 construction.
        "src/kai/backend/orchestrator.py",
        # `if interface is None:` - the same, for the nightly pass.
        "src/kai/backend/nightly.py",
        # Explicit Deep Think route has its own bounded remote-or-Venus model
        # choice; it does not use the ordinary chat router.
        "src/kai/backend/routes/deep_think.py",
    }
    offenders = set()
    for path in sorted((REPO / "src/kai").rglob("*.py")):
        posix = path.relative_to(REPO).as_posix()
        if posix in allowed or posix.startswith("src/kai/brain/"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "ask"
            ):
                offenders.add(posix)

    assert offenders == set(), f"unrouted model calls: {sorted(offenders)}"
