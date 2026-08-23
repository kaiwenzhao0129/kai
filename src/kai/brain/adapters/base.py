"""The interface every model backend implements.

A backend is anything that can turn messages into a completion: Ollama today,
llama.cpp or vLLM later, and a fake one in tests. Callers depend on this
protocol, never on a concrete adapter.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Protocol, runtime_checkable

from kai.brain.messages import Completion, Message


@runtime_checkable
class Adapter(Protocol):
    """Structural interface — implementations need not inherit from this."""

    name: str
    model: str

    def complete(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Completion:
        """Turn messages into a completion.

        Raises `AdapterUnavailableError` if the backend cannot be reached,
        `ModelNotFoundError` if it lacks the model, and `BrainTimeoutError`
        if it does not answer in time.
        """
        ...

    def available(self) -> bool:
        """Whether the backend is reachable right now. Must never raise."""
        ...

    def list_models(self) -> list[str]:
        """Model names the backend can serve."""
        ...

    def stream(self, messages: Sequence[Message]) -> Iterator[str]:
        """Yield text fragments as they are generated.

        Optional. An adapter that cannot stream should not define this; callers
        detect absence with `supports_streaming()` and fall back to `complete()`.
        Raises the same errors as `complete()`.
        """
        ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Turn text into vectors, one per input.

        Optional, and only meaningful on a backend that serves an embedding
        model. Callers detect absence with `supports_embedding()`. Raises the
        same errors as `complete()`.
        """
        ...

    def warm(self) -> bool:
        """Get the model ready to answer, and report whether it worked.

        Optional, and meaningful only for a backend where readiness costs
        something — loading weights across a slow link, typically. An adapter
        with nothing to prepare should not define it.

        Must never raise: a backend that cannot be warmed is a slower first
        answer, not a failure worth stopping a startup for.
        """
        ...


def supports_streaming(adapter: object) -> bool:
    """Whether an adapter implements real streaming.

    Checked explicitly rather than with `hasattr`, because `Protocol` members
    are visible on any structural match and would make every adapter look
    streamable.
    """
    return callable(getattr(adapter, "stream", None))


def supports_warm(adapter: object) -> bool:
    """Whether an adapter has anything to preload. Same check, same reason."""
    return callable(getattr(adapter, "warm", None))


def supports_embedding(adapter: object) -> bool:
    """Whether an adapter can embed text *and* has been told which model to use.

    Two conditions rather than one: an adapter can implement `embed` and still
    have no embedding model configured, which is the default. Reporting True in
    that case would make every caller discover the problem by exception.
    """
    return callable(getattr(adapter, "embed", None)) and bool(
        getattr(adapter, "embed_model", None)
    )
