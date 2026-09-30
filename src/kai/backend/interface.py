"""The one door: everything that asks Kai something comes through here.

Module 22 gave Kai a working router and connected it to two callers - the chat
path and the orchestrator's steps - and said so. Five others were left asking
whatever `Config.brain` named at startup: plan drafting in two places,
conversation summarising, the diary, and the self-check.

The orchestrator was the sharp version. It routed its steps and not its
drafting, in one class, and nothing in the code said why.

That mattered because Module 12's rules exist to make those come out
differently. Summarising a conversation is `CLASSIFICATION` - short, structured,
frequent, `prefer_small=True`, wanting the smallest model that answers. Drafting
a plan is the opposite. Sending both to the one configured model was not a
neutral default; it was the router being right and unconsulted.

## What a caller states, and what it does not

**A caller says what kind of work it is. It never says which model.** The caller
is the only thing that knows it is summarising rather than reasoning; it is the
last thing that should be choosing a model, which is Module 12's whole argument
and the reason `Task` has a `kind` at all.

## One way in, whatever it arrived as

`POST /speech/transcribe` returned text and stopped. `POST /vision/describe`
returned a description and stopped. Nothing carried either into a conversation,
so a surface that wanted to talk to Kai by voice had to know the pipeline and
stitch it together - and the one surface that exists implements four endpoints
of ninety and cannot do voice at all.

So audio and images arrive here, are turned into text by the modules that
already do that, and then follow exactly the same path as typed words. This is
not the voice pipeline: microphone, VAD and barge-in are Module 27, and
perception is Module 28. This is the door they will both knock on.

## What is deliberately not here

The agent loop. Module 25 owns `INPUT -> ... -> RESPOND` and the two questions
`docs/planner.md` and `docs/tools.md` leave open. This module moves callers onto
one door and changes nothing behind it: the write policy, the confirmation
tokens and the READ-only loop are exactly as they were, and no caller gains an
ability it did not have.

Specification: `specs/24-interface.md`
"""

from __future__ import annotations

import contextvars
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from kai.backend import agent
from kai.backend.routing import Selection, Selector, classify
from kai.brain import Brain
from kai.brain.messages import Completion, Message
from kai.errors import SpeechUnavailableError, VisionUnsupportedError
from kai.logging import get_logger
from kai.router import Priority, Task, TaskKind
from kai.tools import ToolManager

log = get_logger(__name__)

__all__ = ["Answer", "Interface", "Question", "current_conversation"]

current_conversation: contextvars.ContextVar[int | None] = contextvars.ContextVar(
    "kai_current_conversation", default=None
)
"""Which conversation the turn being answered belongs to.

Ambient rather than an argument, and only because the alternative is worse. A
tool receives exactly what the model wrote, which is right - the model must not
be able to name a conversation it was not in. But `propose_plan` has to record
which conversation it was asked in, and that is a fact about the request rather
than about the call, so threading it through `agent.run` and `tools.execute`
would put a request concept into two modules that correctly know nothing about
requests.

Set by `Interface.answer` for the duration of one turn and reset after, so
nothing outside a turn can read a stale value.
"""


@dataclass(frozen=True, slots=True)
class Question:
    """What a caller wants answered, in one shape whatever it arrived as.

    Everything except `prompt` has a default, for the same reason `Task` does: a
    caller that only wants a sentence summarised should not have to answer six
    questions to be routed.
    """

    prompt: str

    kind: TaskKind | None = None
    """What sort of work this is. `None` means "decide from the text", which is
    what a chat message wants and what an internal caller never wants - it knows
    already, and guessing would be worse than being told."""

    system: str | None = None
    history: Sequence[Message] = ()
    context: str | None = None
    """The recalled block: memories, knowledge, unfinished work. Assembled by
    `context.py`, kept separate here because it varies per question and must sit
    behind everything stable. See `Brain.build_messages`."""

    use_tools: bool = False

    priority: Priority = Priority.LATENCY
    """Whether anybody is waiting for this.

    `LATENCY` by default, because usually somebody is. `QUALITY` is the flag
    that lets work leave this machine, and Module 12 is emphatic that it is not
    inferred - so it is stated by whoever knows, which is the caller and never
    the prompt."""

    conversation_id: int | None = None
    """The conversation this turn belongs to, when it has one. Carried so that
    long-running work started during the turn can be attributed to it."""

    write_policy: agent.WritePolicy = agent.WritePolicy.STOP
    """What the loop does when the model asks for something that changes state.

    Carried here rather than left to the orchestrator so that a run's steps come
    through the same door as everything else. `COLLECT` is deferral, not
    permission - see `agent.py` - and nothing about the gate changes by being
    reachable from here."""

    model: str | None = None
    """A model the caller named, past the router - the owner's uncensored mode.
    Streamed turns only; `None` is routing as usual."""

    select_for: str | None = None
    """The text to choose tools against, when not the whole prompt. A run's step
    wants its own description rather than the goal, because a plan that reads
    files in one step and writes a summary in the next does not need the same
    tools for both."""

    def task(self) -> Task:
        """The router's vocabulary for this question."""
        if self.kind is None:
            return classify(
                self.prompt, use_tools=self.use_tools, priority=self.priority
            )
        return Task(kind=self.kind, needs_tools=self.use_tools, priority=self.priority)


@dataclass(frozen=True, slots=True)
class Answer:
    """What came back, and enough to say why.

    `selection` is not decoration. Until Module 24 only the chat route could say
    which model answered and why; a summary or a diary entry came back with no
    way to find out at all.
    """

    text: str
    completion: Completion
    selection: Selection
    executed: list[dict[str, Any]] = field(default_factory=list)
    pending: dict[str, Any] | None = None
    stopped: str | None = None
    proposals: list[Any] = field(default_factory=list)
    """Writes recorded under `COLLECT`. None of them have run."""

    @property
    def proposed_plan(self) -> dict[str, Any] | None:
        """The plan Kai drafted this turn, if it drafted one.

        Read back out of the tool results rather than passed alongside them, so
        that `propose_plan` stays an ordinary tool meeting the ordinary gate -
        a second channel from a tool to the response would be the "second front
        door" `skills` was careful not to build.
        """
        for record in self.executed:
            if record.get("tool") == "propose_plan" and record.get("data"):
                return dict(record["data"])
        return None

    @property
    def route(self) -> dict[str, object]:
        return self.selection.as_dict()


class Interface:
    """Assemble, route, run, and say what happened. Once, for every caller."""

    def __init__(
        self,
        selector: Selector,
        *,
        tools: ToolManager | None = None,
        speech: Any = None,
        vision: Any = None,
    ) -> None:
        self._selector = selector
        self._tools = tools
        self._speech = speech
        self._vision = vision

    # -- asking ------------------------------------------------------------

    def answer(self, question: Question) -> Answer:
        """The whole path, once.

        Everything model-dependent happens inside `attempt`, including fitting
        the messages to a budget, so a fallback to another model re-fits to the
        model that actually answers rather than reusing a message list sized for
        the one that did not.
        """
        with_tools = (
            question.use_tools and self._tools is not None and self._tools.enabled
        )

        def attempt(chosen: Brain) -> agent.AgentOutcome:
            messages = self._messages(chosen, question)
            if not with_tools:
                # Wrapped rather than branched on afterwards: one return type
                # means the caller has one shape to handle, and "no tools were
                # offered" and "tools were offered and none were used" are
                # already the same answer to the only question anybody asks.
                return agent.AgentOutcome(
                    completion=chosen.complete(messages), messages=list(messages)
                )
            assert self._tools is not None
            return agent.run(
                chosen,
                self._tools,
                _with_tool_preamble(messages),
                write_policy=question.write_policy,
                select_for=question.select_for,
            )

        token = current_conversation.set(question.conversation_id)
        try:
            outcome, selection = self._selector.call(question.task(), attempt)
        finally:
            # Reset rather than set-to-None: this may be nested, and a turn that
            # raised must not leave the next one holding its conversation.
            current_conversation.reset(token)
        return Answer(
            text=outcome.completion.text,
            completion=outcome.completion,
            selection=selection,
            executed=outcome.executed,
            pending=outcome.pending,
            stopped=outcome.stopped,
            proposals=list(outcome.proposals),
        )

    def text(
        self,
        prompt: str,
        *,
        kind: TaskKind,
        system: str | None = None,
        priority: Priority = Priority.LATENCY,
    ) -> str:
        """Ask for a sentence back, routed by what sort of work it is.

        The shape the internal callers had before this module, plus the one word
        they were missing. `brain.ask(...)` said "answer this"; this says
        "answer this, and it is a summary", which is the whole difference
        between using the router and having one.
        """
        return self.answer(
            Question(prompt=prompt, kind=kind, system=system, priority=priority)
        ).text

    def stream(self, question: Question, *, on_select=None):
        """The same door, delivered as it is generated. Text only.

        Kept because it is the smaller contract and several callers want
        nothing else. `stream_events` is the one that can also run tools.
        """
        for kind, value in self.stream_events(question, on_select=on_select):
            if kind == "text":
                yield value

    def stream_events(self, question: Question, *, on_select=None):
        """Everything `answer` does, reported as it happens.

        Yields `("text", fragment)` as the model writes and `("tool", record)`
        when a read tool has run, and returns the same `Answer` that `answer`
        returns. One door, so a streamed turn and an unstreamed one cannot come
        to disagree about which tools may run.

        This is what `stream` used to say could not exist:

            Tools are deliberately not offered here ... which is why
            POST /chat/stream has never run the agent loop either.

        The obstacle was never the model. It was that `Brain.complete_stream`
        yielded strings and had nowhere to report a tool call, so the two
        features were mutually exclusive at the surface: ticking "let Kai use
        tools" put you back in front of a blank box for the length of the whole
        loop. A generator's return value is that place, and this is the caller
        it was for.
        """
        with_tools = (
            question.use_tools and self._tools is not None and self._tools.enabled
        )
        # `on_select` fires before the first frame, so the route can name the
        # model while the answer is still arriving. The `Answer` at the end
        # needs the same selection, and by then there is no return value to read
        # it from - so it is caught on the way past.
        chosen_selection: list[Selection] = []

        def remember(selection: Selection) -> None:
            chosen_selection.append(selection)
            if on_select is not None:
                on_select(selection)

        def work(chosen: Brain):
            messages = self._messages(chosen, question)
            if not with_tools:
                # Wrapped into the same event shape rather than branched on
                # afterwards, for the reason `answer` gives: "no tools were
                # offered" and "tools were offered and none were used" are the
                # same answer to the only question anybody asks.
                completion = yield from _text_events(chosen.complete_stream(messages))
                return agent.AgentOutcome(
                    completion=completion, messages=list(messages)
                )
            assert self._tools is not None
            return (
                yield from agent.run_streaming(
                    chosen,
                    self._tools,
                    _with_tool_preamble(messages),
                    write_policy=question.write_policy,
                    select_for=question.select_for,
                )
            )

        outcome = yield from _in_conversation(
            self._selector.stream_events(
                question.task(), work, on_select=remember, model=question.model
            ),
            question.conversation_id,
        )

        return Answer(
            text=outcome.completion.text,
            completion=outcome.completion,
            selection=chosen_selection[-1],
            executed=outcome.executed,
            pending=outcome.pending,
            stopped=outcome.stopped,
            proposals=list(outcome.proposals),
        )

    @property
    def default_system(self) -> str:
        """The packaged system prompt. See `Selector.default_brain`."""
        return self._selector.default_brain.system_prompt

    def summariser(self, kind: TaskKind = TaskKind.CLASSIFICATION):
        """A one-argument callable, for the several modules that take one.

        `Memory` takes a distiller, `Planner` takes a drafter, `nightly` takes a
        writer - each so that it never learns a brain exists. That arrangement
        is right and this keeps it: what they receive is still an opaque
        callable, it is simply a routed one now.
        """
        return lambda prompt: self.text(prompt, kind=kind)

    # -- other ways in -----------------------------------------------------

    def hear(self, audio: bytes, language: str | None = None) -> Any:
        """A recording, as a transcript. Module 4 does the work.

        Returns the whole transcript rather than only its text, because a voice
        caller needs more than the words: what language was detected and how
        long the audio was are how a person tells a mis-hearing from a wrong
        answer, and that distinction is the difference between repeating
        yourself and giving up.

        Refuses clearly when nothing can listen. A deployment with no speech
        backend is an ordinary deployment - the desktop has none - and it must
        keep serving text rather than failing somewhere further down with a
        message about a model.
        """
        if self._speech is None or not self._speech.available():
            raise SpeechUnavailableError(
                "no speech backend is configured, so audio cannot be understood; "
                "send text instead"
            )
        return self._speech.transcribe(audio, language)

    def from_audio(self, audio: bytes, language: str | None = None) -> str:
        """A recording, as words."""
        return self.hear(audio, language).text

    def see(self, image: bytes, source: str = "", prompt: str | None = None) -> Any:
        """An image, as an observation. Module 8 does the work.

        `prompt` is the person's question, and it goes to the model that can
        actually see rather than to the one that will answer afterwards.
        `Vision.describe` takes it for exactly this reason - *"which is how a
        caller asks a specific question rather than getting a general
        description and reading it themselves"* - and a generic description
        followed by a chat model reasoning about that description would lose the
        detail the question was about.

        Returns the whole `Description` rather than only its text: the digest
        and the source are how a person tells a misread screenshot from a wrong
        answer, which is the same reason `hear` returns the whole transcript.
        """
        # `Vision.available` is a property; `Speech.available` is a method. The
        # asymmetry is real and this is the file where it bites, so it is
        # written down rather than smoothed over with a helper that would hide
        # which is which. Module 24 called this one as a function, which is a
        # TypeError on any host that has vision switched on - unreachable here,
        # where it is switched off, until a faithful fake exposed it.
        if self._vision is None or not self._vision.available:
            raise VisionUnsupportedError(
                "no vision model is configured, so an image cannot be looked at; "
                "describe it in text instead"
            )
        return self._vision.describe(self._vision.accept(image, source), prompt=prompt)

    def from_image(self, image: bytes, source: str = "") -> str:
        """An image, as words."""
        return self.see(image, source).text

    # -- internals ---------------------------------------------------------

    def _messages(self, brain: Brain, question: Question) -> list[Message]:
        # `system=None` is not "no system prompt" - `build_messages` falls back
        # to the brain's own, which is what a caller that has no opinion wants.
        return brain.build_messages(
            question.prompt,
            system=question.system,
            history=question.history,
            context=question.context,
        )


def _in_conversation(events, conversation_id: int | None):
    """Hold the ambient conversation across a streamed turn.

    `answer` sets the contextvar once and resets it in a `finally`, because it
    is one synchronous call. A streamed turn cannot do that, and the reason is
    worth writing down because it fails *silently*:

    **A contextvar set inside a generator does not survive to the next
    `next()`.** Starlette runs each step of a streaming response in a fresh
    context, so a value set on the first step is gone by the second - and the
    tool calls happen on later steps. Measured, not assumed: a probe generator
    that sets a var and reads it back on the following two steps reads `None`
    both times.

    So `propose_plan` and `recall_conversations` would have seen no conversation
    at all on this path, quietly attributing work to nobody rather than failing.
    The token/reset pair gives itself away louder - `reset` raises *"created in
    a different Context"* - which is how this was found.

    Setting it again at the top of every resumption is the fix. There is no
    token and no reset: the context is discarded after each step regardless, so
    there is nothing to restore and nothing to leak into the next turn.
    """
    while True:
        current_conversation.set(conversation_id)
        try:
            yield next(events)
        except StopIteration as done:
            return done.value


def _text_events(fragments):
    """Fragments as events, keeping the completion the generator returns.

    `yield from` would forward the return value on its own, but not the change
    of shape - and the shape is what lets one consumer read both a plain stream
    and a streamed agent loop.
    """
    while True:
        try:
            yield ("text", next(fragments))
        except StopIteration as done:
            return done.value


def _with_tool_preamble(messages: list[Message]) -> list[Message]:
    """Tell the model that tool output is data.

    A hint, not a control. The control is that the loop only runs READ tools -
    see `kai/backend/agent.py`, which is where that is enforced and where it
    stays.
    """
    if messages and messages[0].role == "system":
        return [
            Message(
                role="system",
                content=f"{messages[0].content}\n\n{agent.TOOL_PREAMBLE}",
            ),
            *messages[1:],
        ]
    return [Message(role="system", content=agent.TOOL_PREAMBLE), *messages]
