"""The vocabulary the brain speaks.

These types are the contract between Kai and *any* model backend. They contain
nothing provider-specific, which is what lets a backend be swapped without
touching callers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A tool the model *asked* for. Nothing has run.

    This is a request, not a decision. Whether it happens is the tool manager's
    call, and for anything above read permission, a human's.
    """

    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Message:
    """One turn in a conversation."""

    role: Role
    content: str
    tool_name: str | None = None
    """Set on `tool` messages: which tool produced this content."""

    def __post_init__(self) -> None:
        if self.role not in ("system", "user", "assistant", "tool"):
            raise ValueError(f"unknown role: {self.role!r}")
        if self.role == "tool" and not self.tool_name:
            raise ValueError("a tool message must name the tool")

    def as_dict(self) -> dict[str, str]:
        payload = {"role": self.role, "content": self.content}
        if self.tool_name:
            payload["tool_name"] = self.tool_name
        return payload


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
    prompt_tokens: int | None = None
    """How many tokens the prompt actually took, as counted by the backend.

    The brain estimates prompt size before sending, because counting exactly
    would mean shipping a tokenizer (see `kai.brain.budget`). This is the
    ground truth coming back, which is what makes the estimate auditable
    instead of merely plausible."""
    prompt_duration_s: float | None = None
    """How long the backend spent evaluating the prompt, before generating.

    Separate from `duration_s`, which times generation only. This is the number
    that shows whether the server reused its KV cache: on a cache hit it only
    evaluates the tokens that are actually new, so a long conversation whose
    prefix is stable costs about the same here as a short one. A value that
    climbs with conversation length means something in front of the prompt is
    changing every turn - see `Brain.build_messages`."""
    tool_calls: tuple[ToolCall, ...] = ()
    """Tools the model asked for. Empty for an ordinary answer."""
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def tokens_per_second(self) -> float | None:
        if not self.tokens or not self.duration_s:
            return None
        return self.tokens / self.duration_s
