"""Brain — the only module that talks to language models.

**This module must not contain** memory, user interface, speech, or
computer-control logic.

Callers do this and nothing more:

    brain = Brain.from_config(config)
    answer = brain.ask("what is a mini PC?")

They never learn which model answered. Swapping Ollama for llama.cpp, or
qwen3:14b for something else, is a config change — see `docs/brain.md`.

Specification: `specs/01-brain.md`
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator, Sequence

from kai.brain import prompts
from kai.brain.adapters import Adapter, build_adapter
from kai.brain.adapters.base import (
    supports_embedding,
    supports_streaming,
    supports_warm,
)
from kai.brain.budget import Budget, estimate_messages
from kai.brain.messages import Completion, Message, Role, ToolCall
from kai.config import BrainConfig, Config
from kai.errors import BrainError
from kai.logging import get_logger

__all__ = [
    "Brain",
    "Observer",
    "Budget",
    "Completion",
    "Message",
    "Role",
    "ToolCall",
    "Adapter",
    "prompts",
    "NAME",
    "SPEC",
]

NAME = "brain"
SPEC = "specs/01-brain.md"

log = get_logger(__name__)

Observer = Callable[[Completion], None]
"""Told about every completion. Supplied by the caller; the brain never learns
what it is for. The backend wires `Recorder.observe` in."""


class Brain:
    """A model-independent interface to a language model."""

    def __init__(
        self,
        adapter: Adapter,
        system_prompt: str | None = None,
        budget: Budget | None = None,
        observer: Observer | None = None,
    ) -> None:
        self._adapter = adapter
        self._system_prompt = (
            system_prompt if system_prompt is not None else prompts.load()
        )
        self._budget = budget
        self._observer = observer

    @classmethod
    def from_config(
        cls, config: Config | BrainConfig, observer: Observer | None = None
    ) -> Brain:
        """Build a Brain from configuration.

        Accepts the whole `Config` or just its `brain` section, so callers are
        not forced to reach into the config object.
        """
        brain_config = config.brain if isinstance(config, Config) else config
        adapter = build_adapter(brain_config)
        generation = brain_config.generation
        log.info(
            "brain using provider=%s model=%s context=%d tokens",
            brain_config.provider,
            brain_config.model,
            generation.context_tokens,
        )
        return cls(
            adapter,
            observer=observer,
            budget=Budget(
                context_tokens=generation.context_tokens,
                reserve_tokens=generation.reserve_tokens,
            ),
        )

    @property
    def model(self) -> str:
        return self._adapter.model

    @property
    def provider(self) -> str:
        return self._adapter.name

    @property
    def system_prompt(self) -> str:
        """The default system prompt, so callers can extend rather than replace it."""
        return self._system_prompt

    def ask(
        self,
        prompt: str,
        *,
        system: str | None = None,
        history: Sequence[Message] = (),
    ) -> str:
        """Ask a question, get text back. The common case.

        `history` is supplied by the caller — the brain is stateless and
        remembers nothing between calls. Conversation state belongs to the
        memory module.
        """
        return self.complete(
            self.build_messages(prompt, system=system, history=history)
        ).text

    def supports_streaming(self) -> bool:
        """Whether the active backend can stream."""
        return supports_streaming(self._adapter)

    def stream(
        self,
        prompt: str,
        *,
        system: str | None = None,
        history: Sequence[Message] = (),
    ) -> Iterator[str]:
        """Yield the answer in fragments as the model produces them.

        Falls back to a single fragment on a backend that cannot stream, so
        callers need one code path rather than two.
        """
        yield from self.complete_stream(
            self.build_messages(prompt, system=system, history=history)
        )

    def complete_stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict] = (),
    ) -> Generator[str, None, Completion]:
        """Stream from an already-assembled message list, and return what was
        generated.

        The counterpart to `complete()`, for callers that build their own
        messages - the backend does, because it splices in recalled memories.

        `tools` are *descriptions*, exactly as in `complete()`: the model can
        name one and cannot reach one. What the return value adds is that a
        caller can see it did, which is what lets a streamed turn run the agent
        loop instead of pretending tools do not exist.

        The non-streaming fallback returns the same shape, so a backend that
        cannot stream stays one code path rather than two.
        """
        messages = self._fit(messages, tools)
        # Bound to a local so the capability check narrows it. `supports_*` are
        # TypeGuards over their argument, and an attribute reached through a
        # wrapper method is not the argument.
        adapter = self._adapter
        if not supports_streaming(adapter):
            log.debug("%s cannot stream; emitting one fragment", self.provider)
            completion = adapter.complete(messages, tools)
            yield completion.text
            return completion
        return (yield from adapter.stream(messages, tools))

    def complete(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Completion:
        """Full completion with metadata, for callers that want the details.

        `tools` are *descriptions*, never callables. The model can name one;
        it cannot reach one.
        """
        messages = self._fit(messages, tools)
        estimated = estimate_messages(messages, tools)
        completion = self._adapter.complete(messages, tools)
        speed = completion.tokens_per_second
        log.info(
            "completion: model=%s tokens=%s%s",
            completion.model,
            completion.tokens,
            f" ({speed:.1f} tok/s)" if speed else "",
        )
        self._check_estimate(estimated, completion.prompt_tokens)
        self._observe(completion)
        return completion

    def _observe(self, completion: Completion) -> None:
        """Hand the completion to whoever is watching, if anyone is.

        The brain does not know what an observer does with it and must not -
        `docs/architecture.md` forbids the brain importing anything that
        records. This is the same shape memory uses for its summariser.

        Failures here are swallowed: measurement that can break the thing it
        measures is a liability, and a lost data point is a far smaller problem
        than a lost answer.
        """
        if self._observer is None:
            return
        try:
            self._observer(completion)
        except Exception:  # noqa: BLE001 - see the docstring
            log.exception("brain observer raised; the answer is unaffected")

    def _fit(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Sequence[Message]:
        """Trim a conversation to the context window, if there is one.

        Done here rather than in `build_messages()` because this is the only
        place every request passes through. The agent loop assembles its own
        conversation and appends up to four thousand characters of tool output
        per iteration (`kai/backend/agent.py`), so a check that lived in
        message assembly would miss the largest single source of overflow in
        the codebase.

        `tools` are passed on because they are part of the prompt. Trimming
        without charging for them is what let a 249-token estimate become a
        659-token request.
        """
        if self._budget is None:
            return messages
        return self._budget.fit(messages, tools)

    def _check_estimate(self, estimated: int, actual: int | None) -> None:
        """Compare the guess against what the backend actually counted.

        The budget is enforced against an estimate (`kai.brain.budget`), and an
        estimate nobody checks is a number that drifts until it is wrong. This
        does not correct anything - it makes the drift visible.

        The threshold is *any* under-estimate, not a tolerance around one. The
        contract `budget.py` states is that the number errs high; a request that
        came in over it has broken that contract, however narrowly, and the
        failure it guards against - silently dropping the system prompt - gives
        no other warning. An earlier version allowed 25% slack and sat quietly
        while every single call under-counted by more than half.
        """
        if not actual or not estimated:
            return
        if actual > estimated:
            log.warning(
                "prompt estimate was low: guessed ~%d tokens, backend counted "
                "%d. Trimming is running against an optimistic number.",
                estimated,
                actual,
            )
        else:
            log.debug("prompt estimate ~%d, actual %d", estimated, actual)

    def build_messages(
        self,
        prompt: str,
        *,
        system: str | None = None,
        history: Sequence[Message] = (),
        context: str | None = None,
    ) -> list[Message]:
        """Assemble the message list sent to the model.

        `context` is per-question material - recalled memories, retrieved
        documents - and it goes last, between the history and the question,
        rather than being folded into the system prompt.

        That position is a performance decision rather than a stylistic one.
        Ollama reuses the KV cache only for the longest common *prefix* of
        consecutive requests. The system prompt and the history are stable from
        one turn to the next, so they stay cached; anything that changes every
        turn placed in front of them invalidates everything behind it and
        forces the whole prompt to be evaluated again. Recall returns different
        memories for every question, so folding it into message[0] means paying
        full prompt evaluation on every turn of every conversation - which
        grows with the conversation, exactly when it hurts most.

        Keeping it a separate system message, rather than appending it to the
        user's text, also preserves the boundary between what the user said and
        what was retrieved on their behalf - the same reason tool output is
        framed as data (`kai/backend/agent.py`).
        """
        system_content = system if system is not None else self._system_prompt
        messages: list[Message] = []
        if system_content:
            messages.append(Message(role="system", content=system_content))
        messages.extend(history)
        if context:
            messages.append(Message(role="system", content=context))
        messages.append(Message(role="user", content=prompt))
        return messages

    def supports_embedding(self) -> bool:
        """Whether this brain can turn text into vectors."""
        return supports_embedding(self._adapter)

    @property
    def embed_model(self) -> str | None:
        """Which model does the embedding, if any. Memory records this so it
        can tell when the model changed and its stored vectors are stale."""
        return getattr(self._adapter, "embed_model", None)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Turn text into vectors, one per input.

        Kept on the brain rather than given to memory directly, because the
        brain is the only module allowed to talk to a model. Memory receives
        this as a plain callable, the same way it receives a summariser, and
        stays unaware that a model exists at all.
        """
        adapter = self._adapter
        if not supports_embedding(adapter):
            raise BrainError(
                f"{self.provider} has no embedding model configured; "
                "set KAI_BRAIN_EMBED_MODEL"
            )
        return adapter.embed(texts)

    def warm(self) -> bool:
        """Get the model loaded and resident before anyone asks it anything.

        Returns False when the backend has nothing to preload, which is not a
        failure - `EchoAdapter` has no weights to load. Never raises.
        """
        adapter = self._adapter
        if not supports_warm(adapter):
            log.debug("%s has nothing to preload", self.provider)
            return False
        return adapter.warm()

    @property
    def budget(self) -> Budget | None:
        """The context window this brain is working within, if it has one."""
        return self._budget

    def available(self) -> bool:
        """Whether the backend is reachable. Never raises."""
        return self._adapter.available()

    def list_models(self) -> list[str]:
        return self._adapter.list_models()
