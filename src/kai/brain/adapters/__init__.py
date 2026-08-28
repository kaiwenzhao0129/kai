"""Adapter registry.

Adding a backend means writing an adapter and registering it here. Nothing else
in Kai changes — that is the point of the module.
"""

from __future__ import annotations

from kai.brain.adapters.base import (
    Adapter,
    Embedding,
    Streaming,
    Warmable,
    supports_streaming,
    supports_warm,
)
from kai.brain.adapters.echo import EchoAdapter
from kai.brain.adapters.ollama import OllamaAdapter
from kai.config import BrainConfig
from kai.errors import BrainError

__all__ = [
    "Adapter",
    "Embedding",
    "Streaming",
    "Warmable",
    "EchoAdapter",
    "OllamaAdapter",
    "build_adapter",
    "supports_streaming",
    "supports_warm",
    "PROVIDERS",
]

PROVIDERS = ("ollama", "echo")


def build_adapter(config: BrainConfig) -> Adapter:
    """Construct the adapter named by `config.provider`."""
    if config.provider == "ollama":
        return OllamaAdapter(
            model=config.model,
            base_url=config.base_url,
            timeout=config.timeout,
            think=config.think,
            generation=config.generation,
            embed_model=config.embed_model,
        )
    if config.provider == "echo":
        return EchoAdapter(model=config.model)
    raise BrainError(
        f"unknown brain provider {config.provider!r}; "
        f"expected one of {', '.join(PROVIDERS)}"
    )
