"""The interface every model backend implements.

A backend is anything that can turn messages into a completion: Ollama today,
llama.cpp or vLLM later, and a fake one in tests. Callers depend on this
protocol, never on a concrete adapter.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from kai.brain.messages import Completion, Message


@runtime_checkable
class Adapter(Protocol):
    """Structural interface — implementations need not inherit from this."""

    name: str
    model: str

    def complete(self, messages: Sequence[Message]) -> Completion:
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
