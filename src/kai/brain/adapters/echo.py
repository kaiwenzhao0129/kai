"""A backend that needs no network, no GPU, and no model.

Exists so the rest of Kai can be developed and tested without Ollama running,
and so tests are deterministic. Set `KAI_BRAIN_PROVIDER=echo` to use it.
"""

from __future__ import annotations

from collections.abc import Sequence

from kai.brain.messages import Completion, Message


class EchoAdapter:
    """Returns the last user message, prefixed. Deterministic by design."""

    name = "echo"

    def __init__(self, model: str = "echo") -> None:
        self.model = model

    def complete(self, messages: Sequence[Message]) -> Completion:
        last_user = next(
            (m.content for m in reversed(messages) if m.role == "user"), ""
        )
        text = f"echo: {last_user}"
        return Completion(
            text=text,
            model=self.model,
            tokens=len(text.split()),
            duration_s=0.0,
            raw={"adapter": "echo"},
        )

    def available(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return [self.model]
