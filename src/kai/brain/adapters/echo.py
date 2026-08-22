"""A backend that needs no network, no GPU, and no model.

Exists so the rest of Kai can be developed and tested without Ollama running,
and so tests are deterministic. Set `KAI_BRAIN_PROVIDER=echo` to use it.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from kai.brain.messages import Completion, Message


class EchoAdapter:
    """Returns the last user message, prefixed. Deterministic by design."""

    name = "echo"

    def __init__(self, model: str = "echo") -> None:
        self.model = model

    def complete(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Completion:
        del tools  # the echo backend never asks for tools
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

    def stream(self, messages: Sequence[Message]) -> Iterator[str]:
        """Yield word by word so streaming consumers can be tested."""
        text = self.complete(messages).text
        for index, word in enumerate(text.split()):
            yield word if index == 0 else f" {word}"

    def available(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return [self.model]
