"""Kai speaking first: the `speak_up` action and `GET /device/said`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from kai.backend.actions import BUILTIN, Context
from kai.backend.device import Device
from kai.backend.speakup import Said, clean
from kai.memory import Memory


class _Device(Device):
    def __init__(self, watchers: int) -> None:
        super().__init__()
        self._watchers = watchers

    @property
    def subscriber_count(self) -> int:
        return self._watchers


class _Interface:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.asked: list[tuple[str, str | None]] = []

    def text(self, prompt, *, kind, system=None, priority=None):
        self.asked.append((prompt, system))
        return self.reply


def _run(
    *,
    watchers=1,
    reply="<relaxed>Quiet evening. How did the build go?",
    last_activity=None,
    arguments=None,
):
    memory = Memory.in_memory()
    if last_activity is not None:
        memory.last_activity = lambda: last_activity  # type: ignore[method-assign]
    parts = {
        "device": _Device(watchers),
        "memory": memory,
        "interface": _Interface(reply),
        "said": Said(),
        "config": SimpleNamespace(
            backend=SimpleNamespace(location="San Diego, CA", pinned=())
        ),
    }
    outcome = BUILTIN["speak_up"](arguments or {}, Context(parts))
    return outcome, parts


def test_she_speaks_records_it_and_moves_the_bus() -> None:
    outcome, parts = _run()
    line = parts["said"].latest()
    assert outcome.startswith("said #1")
    assert line.text == "Quiet evening. How did the build go?"  # marker stripped
    assert parts["device"].state.said == 1
    assert parts["device"].state.emotion == "relaxed"
    turns = parts["memory"].history(line.conversation_id)
    assert [(t.role, t.content) for t in turns] == [("assistant", line.text)]


def test_only_her_own_state_reaches_the_model() -> None:
    _, parts = _run(arguments={"hint": "It is evening."})
    prompt, system = parts["interface"].asked[0]
    assert "It is evening." in prompt
    assert "Right now: " in system and "San Diego, CA" in system
    # Nothing recalled from memory, nothing inbound.
    assert "Things you remember" not in system and "stranger" not in system


def test_not_to_an_empty_room() -> None:
    outcome, parts = _run(watchers=0)
    assert outcome == "not said: nobody has her page open"
    assert parts["interface"].asked == [] and parts["said"].latest() is None


def test_not_into_a_conversation() -> None:
    recent = datetime.now(UTC) - timedelta(minutes=5)
    outcome, parts = _run(last_activity=recent)
    assert outcome == "not said: a conversation is under way"
    assert parts["interface"].asked == []
    old = datetime.now(UTC) - timedelta(hours=2)
    assert _run(last_activity=old)[0].startswith("said")


@pytest.mark.parametrize("reply", ["SKIP", "skip.", '"SKIP"', "   "])
def test_she_may_say_nothing(reply: str) -> None:
    outcome, parts = _run(reply=reply)
    assert outcome == "not said: nothing worth saying"
    assert parts["said"].latest() is None and parts["device"].state.said == 0


def test_a_long_line_is_cut_at_a_word() -> None:
    text = clean("word " * 200)
    assert text is not None and text.endswith(" ...") and len(text) < 410


def test_the_page_can_read_the_line(client) -> None:
    assert client.get("/device/said").json() == {}
    line = client.app.state.said.add("Hello from Kai.", 7)
    got = client.get("/device/said").json()
    assert got["id"] == line.id and got["text"] == "Hello from Kai."
    assert got["conversation_id"] == 7
    assert client.get("/device").json()["said"] == 0
