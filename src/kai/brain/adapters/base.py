"""The interface every model backend implements.

A backend is anything that can turn messages into a completion: Ollama today,
llama.cpp or vLLM later, and a fake one in tests. Callers depend on this
protocol, never on a concrete adapter.
"""

from __future__ import annotations

from collections.abc import Generator, Sequence
from typing import Protocol, TypeGuard, runtime_checkable

from kai.brain.messages import Completion, Message


@runtime_checkable
class Adapter(Protocol):
    """The surface every backend must have.

    Deliberately small. `stream`, `embed` and `warm` are *optional* - the
    docstrings said so from the start, and declaring them here contradicted
    that: a protocol member is required, so an adapter without `embed` did not
    structurally match `Adapter` at all. The type checker found the
    contradiction; `EchoAdapter` had been failing it silently.

    They are separate protocols below, which is what the `supports_*` helpers
    were always testing for.
    """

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


@runtime_checkable
class Streaming(Protocol):
    """An adapter that can yield fragments as they are generated."""

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict] = (),
    ) -> Generator[str, None, Completion]:
        """Yield text fragments as they are generated, then return the whole
        completion.

        Raises the same errors as `complete()`.

        The return value is what makes streaming and tools compatible. A
        generator's return reaches its caller through `yield from`, so text-only
        consumers are unchanged while a caller that needs to know whether the
        model named a tool can read it from the same pass. Before this, `stream`
        yielded strings and nothing else, so `/chat/stream` could not run the
        agent loop and the two features were mutually exclusive.
        """
        ...


@runtime_checkable
class Embedding(Protocol):
    """An adapter that can turn text into vectors."""

    embed_model: str | None

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Turn text into vectors, one per input.

        Raises the same errors as `complete()`.
        """
        ...


@runtime_checkable
class Warmable(Protocol):
    """An adapter where being ready costs something worth paying in advance."""

    def warm(self) -> bool:
        """Get the model ready to answer, and report whether it worked.

        Must never raise: a backend that cannot be warmed is a slower first
        answer, not a failure worth stopping a startup for.
        """
        ...


def supports_streaming(adapter: object) -> TypeGuard[Streaming]:
    """Whether an adapter implements real streaming.

    A `TypeGuard`, so a caller that has asked the question may then use the
    answer: the whole point of these helpers is that the optional half of the
    interface is reached only after checking for it, and the return type is
    what tells a checker the check happened.

    Checked with `getattr` rather than `isinstance`, because a `runtime_checkable`
    protocol matches on method *names* and would call almost anything streamable.

    **Neither check sees signatures**, and that became a real hazard when
    `stream` gained a `tools` argument: an adapter still carrying the old
    one-argument version passes here and then raises `TypeError` at the call,
    which surfaces nowhere near the cause. Found exactly that way - a test
    double with the old shape produced an empty SSE response rather than the
    error event it was asserting. Adapters live in this repository, so the fix
    is to update them; the trap is written down because the check cannot.
    """
    return callable(getattr(adapter, "stream", None))


def supports_warm(adapter: object) -> TypeGuard[Warmable]:
    """Whether an adapter has anything to preload. Same check, same reason."""
    return callable(getattr(adapter, "warm", None))


def supports_embedding(adapter: object) -> TypeGuard[Embedding]:
    """Whether an adapter can embed text *and* has been told which model to use.

    Two conditions rather than one: an adapter can implement `embed` and still
    have no embedding model configured, which is the default. Reporting True in
    that case would make every caller discover the problem by exception.
    """
    return callable(getattr(adapter, "embed", None)) and bool(
        getattr(adapter, "embed_model", None)
    )
