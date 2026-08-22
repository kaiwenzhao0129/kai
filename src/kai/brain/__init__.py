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

from collections.abc import Iterator, Sequence

from kai.brain import prompts
from kai.brain.adapters import Adapter, build_adapter
from kai.brain.adapters.base import supports_streaming
from kai.brain.messages import Completion, Message, Role, ToolCall
from kai.config import BrainConfig, Config
from kai.logging import get_logger

__all__ = [
    "Brain",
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


class Brain:
    """A model-independent interface to a language model."""

    def __init__(
        self,
        adapter: Adapter,
        system_prompt: str | None = None,
    ) -> None:
        self._adapter = adapter
        self._system_prompt = (
            system_prompt if system_prompt is not None else prompts.load()
        )

    @classmethod
    def from_config(cls, config: Config | BrainConfig) -> Brain:
        """Build a Brain from configuration.

        Accepts the whole `Config` or just its `brain` section, so callers are
        not forced to reach into the config object.
        """
        brain_config = config.brain if isinstance(config, Config) else config
        adapter = build_adapter(brain_config)
        log.info(
            "brain using provider=%s model=%s",
            brain_config.provider,
            brain_config.model,
        )
        return cls(adapter)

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

    def complete_stream(self, messages: Sequence[Message]) -> Iterator[str]:
        """Stream from an already-assembled message list.

        The counterpart to `complete()`, for callers that build their own
        messages - the backend does, because it splices in recalled memories.
        """
        if not self.supports_streaming():
            log.debug("%s cannot stream; emitting one fragment", self.provider)
            yield self._adapter.complete(messages).text
            return
        yield from self._adapter.stream(messages)

    def complete(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Completion:
        """Full completion with metadata, for callers that want the details.

        `tools` are *descriptions*, never callables. The model can name one;
        it cannot reach one.
        """
        completion = self._adapter.complete(messages, tools)
        speed = completion.tokens_per_second
        log.info(
            "completion: model=%s tokens=%s%s",
            completion.model,
            completion.tokens,
            f" ({speed:.1f} tok/s)" if speed else "",
        )
        return completion

    def build_messages(
        self,
        prompt: str,
        *,
        system: str | None = None,
        history: Sequence[Message] = (),
    ) -> list[Message]:
        """Assemble the message list sent to the model."""
        system_content = system if system is not None else self._system_prompt
        messages: list[Message] = []
        if system_content:
            messages.append(Message(role="system", content=system_content))
        messages.extend(history)
        messages.append(Message(role="user", content=prompt))
        return messages

    def available(self) -> bool:
        """Whether the backend is reachable. Never raises."""
        return self._adapter.available()

    def list_models(self) -> list[str]:
        return self._adapter.list_models()
