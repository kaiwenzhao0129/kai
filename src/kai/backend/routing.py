"""Turning a request into a routed brain call.

Module 12 decides which model, on which machine, should answer. Module 1 talks
to one model and must never learn that others exist. Neither may import the
other - `docs/architecture.md` says so of the first direction, and the second is
the same bug facing the other way: a brain that consults a router has learned
that models are plural, which is precisely the knowledge Module 1 was built
without.

So the join belongs here, where every other composition in this codebase already
lives. `context.py` reads four modules at once and `orchestrator.py` holds four
more, for the same reason: composing modules is the backend's job.

## Why a provider rather than a `model=` argument

A `Brain` binds one adapter at construction and every call goes to it. The
obvious way to route is to thread a `model=` argument through `ask`, `stream`
and `complete` - and that is the wrong fix twice over. It puts model selection
inside the one module that must not know models are plural, and once added it
has to be threaded through every call site that will ever exist.

Instead the brain stays immutable and single-model, and the backend holds
something that maps a `Route` to a brain for that route. Selection moves; the
brain does not change at all.

## Falling back is a result, not an error

The router returns `None` rather than guessing, and a node that answered a probe
a minute ago can still be gone now. Neither may become an error page: the
configured model is a perfectly good answer to "nothing better is available".

What must not happen is that it be *silent*. Every fallback here is logged with
the reason, and the reason travels back to the caller, because "why did it use
the small model" is asked of a reply, not of a routing endpoint.

Specification: `specs/22-integration.md`
"""

from __future__ import annotations

import re
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, replace
from typing import Any, TypeVar

from kai.brain import Brain
from kai.config import Config, GenerationConfig
from kai.errors import BrainError, KaiError
from kai.logging import get_logger
from kai.nodes import Runtime
from kai.router import Priority, Route, Router, Task, TaskKind

log = get_logger(__name__)

T = TypeVar("T")

__all__ = [
    "BrainProvider",
    "Selection",
    "Selector",
    "classify",
]


# -- classification ----------------------------------------------------------

_FENCE = re.compile(r"```")
_CODING = re.compile(
    r"\b(write|fix|debug|refactor|implement)\b[^.?!]{0,40}\b"
    r"(code|function|class|method|script|program|module|test|regex|query|"
    r"sql|bug|traceback|stack ?trace)\b",
    re.IGNORECASE,
)


def classify(
    prompt: str,
    *,
    use_tools: bool = False,
    context_tokens: int | None = None,
    priority: Priority = Priority.LATENCY,
) -> Task:
    """What kind of work this is, in Module 12's vocabulary.

    Rules, not inference. Asking a model which model to ask is a second
    inference on the latency path, and `kai/router/__init__.py` refuses it in as
    many words; classifying with one here would smuggle it back in.

    Deliberately narrow. `TaskKind.REASONING` is not inferred at all, because
    Module 12 defines it as *"the caller is saying so, not the router guessing
    it from the prompt"* - and this is the router guessing from the prompt. Nor
    is `EMBEDDING` or `VISION`: those arrive through their own paths and never
    look like a chat message.

    That leaves coding, which is worth detecting because the router's rules
    prefer a coder model for it and its chat rule actively avoids one. The
    signals are a fenced code block or an explicit request to write or fix
    something nameable as code. Both are narrow on purpose: a false positive
    sends ordinary conversation to a model chosen for being good at Python and
    unremarkable at everything else, which is a worse failure than not routing
    at all.
    """
    kind = (
        TaskKind.CODING
        if _FENCE.search(prompt) or _CODING.search(prompt)
        else TaskKind.CHAT
    )
    return Task(
        kind=kind,
        # Defaults to `LATENCY`, because most callers do have somebody waiting
        # and the default has to be the safe one. Still never inferred from the
        # prompt: `QUALITY` is what lets work leave this machine, and that is not
        # a thing to decide on a user's behalf from the text of their question.
        #
        # Module 29 lets a *caller* state it, which is different - a nightly
        # pass at three in the morning knows something about who is waiting that
        # no amount of reading the prompt would reveal.
        priority=priority,
        needs_tools=use_tools,
        context_tokens=context_tokens,
    )


# -- brains, keyed by route --------------------------------------------------


class BrainProvider:
    """A brain per `(node, model)`, built once and kept.

    Construction is not free - it builds an adapter and an HTTP client - and a
    route is stable, so building one per request would pay that cost forever to
    get the same object back. The cache is unbounded because its key space is
    the registry's: the number of models on the number of machines, which is a
    handful, and both are already in memory.
    """

    def __init__(
        self,
        config: Config,
        default: Brain,
        *,
        observer_for: Callable[[str], object] | None = None,
    ) -> None:
        self._config = config
        self._default = default
        self._observer_for = observer_for
        self._cache: dict[tuple[str, str], Brain] = {}
        self._pinned: dict[tuple[str, str, str], Brain] = {}
        self.sampling: dict[str, GenerationConfig] = {}
        """Generation settings for a named model, when they differ from the
        deployment's - the uncensored model loops on its own replies at the
        settings the everyday model is happy with."""

    @property
    def default(self) -> Brain:
        """The brain from configuration. What answers when routing cannot."""
        return self._default

    @property
    def count(self) -> int:
        """How many routed brains have been built. For tests and reporting."""
        return len(self._cache)

    def for_route(self, route: Route) -> Brain:
        """A brain addressed at this route.

        Raises `BrainError` if one cannot be built - a runtime with no adapter,
        say. The caller falls back rather than failing, but it has to be told
        that it is falling back, so this does not quietly return the default.
        """
        address = route.address
        if address == self._address_of_default():
            # The configured model, reached by routing. Returning the brain that
            # already exists keeps the promise of one brain per address, and
            # keeps its observer and budget rather than building a second set.
            return self._default

        cached = self._cache.get(address)
        if cached is not None:
            return cached

        brain = Brain.from_config(
            self._config_for(route),
            observer=(
                self._observer_for(route.node.name)  # type: ignore[arg-type]
                if self._observer_for is not None
                else None
            ),
        )
        self._cache[address] = brain
        return brain

    @property
    def generation(self) -> GenerationConfig:
        """How this deployment asks models to generate."""
        return self._config.brain.generation

    def for_model(
        self, model: str, *, generation: GenerationConfig | None = None
    ) -> Brain:
        """A brain for a model on this machine, named by the caller rather than
        chosen by the router - the owner's uncensored mode. `generation`
        overrides sampling, for a short deterministic check."""
        if model == self._config.brain.model and generation is None:
            return self._default
        if generation is None:
            generation = self.sampling.get(model)
        key = (self._config.nodes.local_name, model, repr(generation))
        cached = self._pinned.get(key)
        if cached is not None:
            return cached
        brain = Brain.from_config(
            replace(
                self._config.brain,
                model=model,
                generation=generation or self._config.brain.generation,
            ),
            observer=(
                self._observer_for(self._config.nodes.local_name)  # type: ignore[arg-type]
                if self._observer_for is not None
                else None
            ),
        )
        self._pinned[key] = brain
        return brain

    def _config_for(self, route: Route):
        """The configured brain section, redirected at this route.

        Everything except where to go is kept: timeout, generation settings and
        the rest are how this deployment wants models spoken to, not facts about
        one model.
        """
        provider = _provider_for(route.node.runtime)
        return replace(
            self._config.brain,
            provider=provider,
            model=route.model.name,
            base_url=route.node.base_url,
        )

    def _address_of_default(self) -> tuple[str, str]:
        return (self._config.nodes.local_name, self._config.brain.model)


def _provider_for(runtime: Runtime) -> str:
    """The brain provider that speaks to this runtime.

    They share a name by construction - `Runtime.for_provider` is the inverse -
    so this is a cast rather than a table. A runtime with no adapter yet raises
    from `build_adapter`, which is the honest failure: the route was real and
    Kai cannot speak to it.

    `str()` rather than `.value` because `Runtime` is a `StrEnum` and this must
    not be the thing that raises. A registry loaded from somewhere unexpected
    could hold a plain string, and turning that into an `AttributeError` here
    would escape the fallback and take the request down - the precise outcome
    every other path in this module exists to avoid.
    """
    return str(runtime)


# -- selection ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Selection:
    """Which brain answered, and why that one."""

    brain: Brain
    route: Route | None
    reason: str
    """One sentence for whoever asks why this model answered. Always set,
    including when nothing was routed - especially then."""

    fell_back: bool = False
    """Whether the configured brain answered instead of a routed one."""

    @property
    def node(self) -> str | None:
        return self.route.node.name if self.route else None

    def as_dict(self) -> dict[str, object]:
        return {
            "node": self.node,
            "model": self.brain.model,
            "reason": self.reason,
            "fell_back": self.fell_back,
        }


class Selector:
    """The one place a request becomes a routed brain call.

    Two callers use it - the chat path and the orchestrator's steps - and they
    use the same one deliberately. Two copies of "ask the router, get a brain,
    fall back if that fails" would drift, and the half that drifted would be the
    half nobody was watching.
    """

    def __init__(
        self,
        router: Router | None,
        brains: BrainProvider,
        *,
        reserved: frozenset[str] = frozenset(),
    ) -> None:
        self._router = router
        self._brains = brains
        self._reserved = reserved
        """Models that answer only when a caller names them - the uncensored
        one. The router prefers whatever is already loaded, so without this,
        after one uncensored turn every ordinary turn went to that model,
        unchecked, until the usual one was loaded again (seen live,
        2026-09-30: a turn whose check failed was answered by it anyway)."""

    @property
    def default_brain(self) -> Brain:
        """The configured brain, for a caller that must build a system prompt
        before a model has been chosen. Reading it is not routing around the
        selector - the chat route needs the packaged prompt as a fallback, and
        that string is the same whichever model ends up answering."""
        return self._brains.default

    def select(self, task: Task, *, model: str | None = None) -> Selection:
        """Choose a brain for this task. Never raises; falls back instead.

        `model` pins the answer to one model on this machine, past the router:
        a person chose it (the uncensored mode), so nothing is inferred."""
        if model:
            try:
                brain = self._brains.for_model(model)
            except (BrainError, KaiError) as exc:
                return self._fallback(f"cannot build {model}: {exc}")
            return Selection(brain=brain, route=None, reason=f"{model}, as asked")
        if self._router is None:
            return self._fallback("no router configured")

        route = self._router.route(task)
        if route is None:
            # Module 12 returns None rather than guessing. Degrading to the
            # configured model is the honest reading of that, and it is recorded
            # rather than silent.
            return self._fallback(f"no route for {task.kind.value}")
        if route.model.name in self._reserved:
            return self._fallback(f"{route.model.name} answers only when asked for")

        try:
            brain = self._brains.for_route(route)
        except (BrainError, KaiError) as exc:
            log.info("cannot build a brain for %s: %s; using the default", route, exc)
            return self._fallback(f"cannot reach {route.node.name}: {exc}")

        return Selection(brain=brain, route=route, reason=route.reason)

    def call(self, task: Task, work: Callable[[Brain], T]) -> tuple[T, Selection]:
        """Do `work` with the brain this task routes to, or with the default.

        The fallback that `select` cannot do. A node is only known to be
        unreachable when something tries to reach it: it answered a probe some
        seconds ago, and the registry is a snapshot rather than a promise. So a
        routed call that fails is retried once against the configured brain,
        which is the difference between a slow answer and an error page.

        Retried exactly once, and never when the default is what already failed
        - a second attempt at the thing that just raised is a way to take twice
        as long to return the same error.
        """
        selection = self.select(task)
        try:
            return work(selection.brain), selection
        except KaiError as exc:
            if selection.fell_back:
                raise
            log.warning(
                "routed call to %s failed (%s); retrying on the configured model",
                selection.route,
                exc,
            )
            degraded = self._fallback(
                f"{selection.node} failed mid-request ({type(exc).__name__})"
            )
            return work(degraded.brain), degraded

    def stream(
        self,
        task: Task,
        work: Callable[[Brain], Iterator[str]],
        *,
        on_select: Callable[[Selection], None] | None = None,
    ) -> Iterator[str]:
        """The streaming counterpart, with the same one retry.

        Only before the first fragment. Once bytes have reached the client the
        answer has started, and restarting it on another model would deliver two
        beginnings of two different replies with no way for the client to tell
        that the first one was abandoned.

        `on_select` is told which brain is being used, and told again if the
        first one failed and the default took over. A streaming caller cannot
        read a return value until the stream is finished, and by then it has
        already had to name the model in a frame.
        """
        selection = self.select(task)
        if on_select is not None:
            on_select(selection)
        try:
            stream = work(selection.brain)
            first = next(stream, None)
        except KaiError as exc:
            if selection.fell_back:
                raise
            log.warning(
                "routed stream to %s failed before any output (%s); "
                "restarting on the configured model",
                selection.route,
                exc,
            )
            selection = self._fallback(
                f"{selection.node} failed before answering ({type(exc).__name__})"
            )
            if on_select is not None:
                on_select(selection)
            stream = work(selection.brain)
            first = next(stream, None)

        if first is not None:
            yield first
        yield from stream

    def stream_events(
        self,
        task: Task,
        work: Callable[[Brain], Generator[Any, None, Any]],
        *,
        on_select: Callable[[Selection], None] | None = None,
        model: str | None = None,
    ) -> Generator[Any, None, Any]:
        """`stream`, for work that has something to say when it finishes.

        Same routing and the same single retry, before the first item only, for
        the same reason: once anything has reached the client, restarting on
        another model delivers two beginnings of two different replies.

        The difference is `next(stream, None)`. That default swallows
        `StopIteration`, and with it the generator's return value - which is
        fine for a stream of text and fatal for a streamed agent loop, because a
        generation that calls a tool yields **no text at all**. The outcome
        would be lost exactly on the turn that had the most to report.
        """
        selection = self.select(task, model=model)
        if on_select is not None:
            on_select(selection)

        def start(chosen: Brain):
            stream = work(chosen)
            try:
                return stream, next(stream), None
            except StopIteration as done:
                return stream, None, done

        try:
            stream, first, finished = start(selection.brain)
        except KaiError as exc:
            if selection.fell_back:
                raise
            log.warning(
                "routed stream to %s failed before any output (%s); "
                "restarting on the configured model",
                selection.route,
                exc,
            )
            selection = self._fallback(
                f"{selection.node} failed before answering ({type(exc).__name__})"
            )
            if on_select is not None:
                on_select(selection)
            stream, first, finished = start(selection.brain)

        if finished is not None:
            return finished.value
        yield first
        return (yield from stream)

    def _fallback(self, why: str) -> Selection:
        log.info("using the configured model: %s", why)
        return Selection(
            brain=self._brains.default,
            route=None,
            reason=why,
            fell_back=True,
        )
