"""The vocabulary the brain speaks.

These types are the contract between Kai and *any* model backend. They contain
nothing provider-specific, which is what lets a backend be swapped without
touching callers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class Message:
    """One turn in a conversation."""

    role: Role
    content: str

    def __post_init__(self) -> None:
        if self.role not in ("system", "user", "assistant"):
            raise ValueError(f"unknown role: {self.role!r}")

    def as_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass(frozen=True, slots=True)
class Completion:
    """What a backend returned, normalised.

    `raw` keeps the provider's original response for debugging. Callers should
    not read it — anything they need belongs in a named field instead.
    """

    text: str
    model: str
    tokens: int | None = None
    duration_s: float | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def tokens_per_second(self) -> float | None:
        if not self.tokens or not self.duration_s:
            return None
        return self.tokens / self.duration_s
