"""Streaming and tools, which used to be mutually exclusive.

`Interface.stream` said so plainly: *"Tools are deliberately not offered here
... which is why `POST /chat/stream` has never run the agent loop either."* The
obstacle was not the model — it was that `stream()` yielded strings and had
nowhere to report that the model had named a tool. Ollama's own adapter said as
much in a comment: *"there is nowhere to return them"*.

A generator's return value is that place. These tests hold the two halves: the
text a consumer streams, and the completion the same pass hands back.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from kai.brain import Brain
from kai.brain.adapters import EchoAdapter
from kai.brain.messages import Completion, Message, ToolCall


class Scripted:
    """Streams a prepared completion, and records the tools it was offered."""

    name = "scripted"
    model = "scripted"

    def __init__(self, completion: Completion) -> None:
        self._completion = completion
        self.offered: list[Sequence[dict]] = []

    def complete(self, messages, tools=()) -> Completion:
        self.offered.append(list(tools))
        return self._completion

    def stream(self, messages, tools=()):
        self.offered.append(list(tools))
        for word in self._completion.text.split():
            yield word + " "
        return self._completion

    def available(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return [self.model]


class CannotStream:
    """No `stream` at all. The fallback has to produce the same shape."""

    name = "unary"
    model = "unary"

    def __init__(self, completion: Completion) -> None:
        self._completion = completion
        self.offered: list[Sequence[dict]] = []

    def complete(self, messages, tools=()) -> Completion:
        self.offered.append(list(tools))
        return self._completion

    def available(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return [self.model]


SCHEMA = [{"type": "function", "function": {"name": "read_file", "parameters": {}}}]
ASKED = Message(role="user", content="what is in notes.md")


def drain(generator):
    """Everything a text consumer sees, plus what the generator returned."""
    fragments = []
    while True:
        try:
            fragments.append(next(generator))
        except StopIteration as done:
            return "".join(fragments), done.value


def test_the_stream_returns_what_it_streamed() -> None:
    """The return value and the fragments must never disagree about what the
    model said, so it is reassembled from what was yielded."""
    adapter = Scripted(Completion(text="the disks are fine", model="scripted"))
    brain = Brain(adapter, system_prompt="SYS")

    text, completion = drain(brain.complete_stream([ASKED]))

    assert text.strip() == "the disks are fine"
    assert completion.text == "the disks are fine"


def test_a_tool_call_survives_the_stream() -> None:
    """The whole point. A streamed generation that names a tool has to say so,
    or a streamed turn can never run the agent loop."""
    call = ToolCall(name="read_file", arguments={"path": "notes.md"})
    adapter = Scripted(Completion(text="", model="scripted", tool_calls=(call,)))
    brain = Brain(adapter, system_prompt="SYS")

    text, completion = drain(brain.complete_stream([ASKED], SCHEMA))

    # Ollama reports the call in a structured field rather than in the token
    # stream, so what a person would have seen is nothing.
    assert text == ""
    assert [c.name for c in completion.tool_calls] == ["read_file"]
    assert completion.tool_calls[0].arguments == {"path": "notes.md"}


def test_the_schemas_reach_the_adapter() -> None:
    adapter = Scripted(Completion(text="ok", model="scripted"))
    brain = Brain(adapter, system_prompt="SYS")

    drain(brain.complete_stream([ASKED], SCHEMA))

    assert adapter.offered == [SCHEMA]


def test_offering_nothing_is_still_the_default() -> None:
    """Every caller that predates this passes no tools and must be unaffected."""
    adapter = Scripted(Completion(text="ok", model="scripted"))
    brain = Brain(adapter, system_prompt="SYS")

    drain(brain.complete_stream([ASKED]))

    assert adapter.offered == [[]]


def test_a_backend_that_cannot_stream_returns_the_same_shape() -> None:
    """One code path, not two - which is the promise `complete_stream` has made
    since it was written."""
    call = ToolCall(name="read_file", arguments={})
    adapter = CannotStream(
        Completion(text="all at once", model="unary", tool_calls=(call,))
    )
    brain = Brain(adapter, system_prompt="SYS")

    text, completion = drain(brain.complete_stream([ASKED], SCHEMA))

    assert text == "all at once"
    assert completion.text == "all at once"
    assert [c.name for c in completion.tool_calls] == ["read_file"]
    assert adapter.offered == [SCHEMA]


def test_the_echo_adapter_answers_the_same_way() -> None:
    """It is what the suite streams against, so it has to carry the contract."""
    brain = Brain(EchoAdapter(), system_prompt="SYS")

    text, completion = drain(brain.complete_stream([ASKED]))

    assert text
    assert completion.text == text
    assert completion.model


def test_yield_from_forwards_the_return() -> None:
    """How every real consumer will reach it, so it is asserted rather than
    assumed."""
    adapter = Scripted(Completion(text="two words", model="scripted"))
    brain = Brain(adapter, system_prompt="SYS")

    def consumer():
        return (yield from brain.complete_stream([ASKED]))

    text, completion = drain(consumer())
    assert text.strip() == "two words"
    assert completion.text == "two words"


def test_an_empty_message_list_still_refuses() -> None:
    """Unchanged, and worth pinning: the guard is before any yielding, so it
    raises on the first `next()` rather than silently producing nothing."""
    from kai.brain.adapters.ollama import OllamaAdapter
    from kai.config import GenerationConfig
    from kai.errors import BrainError

    adapter = OllamaAdapter(
        model="m", base_url="http://127.0.0.1:1", generation=GenerationConfig()
    )
    with pytest.raises(BrainError, match="empty message list"):
        next(adapter.stream([]))
