"""Tasks, routes, and the vocabulary in between."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from kai.nodes import Model, Node


class TaskKind(StrEnum):
    """What is being asked for, coarsely.

    Coarse on purpose. A taxonomy fine enough to describe every request is a
    taxonomy nobody fills in correctly, and the router only needs enough to
    tell a coding question from an embedding job.
    """

    CHAT = "chat"
    REASONING = "reasoning"
    """Worth a slower, stronger model. The caller is saying so, not the router
    guessing it from the prompt."""

    CODING = "coding"
    CLASSIFICATION = "classification"
    """Short, structured, high-volume. Wants the smallest thing that works."""

    EMBEDDING = "embedding"
    VISION = "vision"


class Priority(StrEnum):
    """What to trade away when the options differ."""

    LATENCY = "latency"
    """Somebody is waiting. The nearest capable node wins. The default, because
    most requests have a person on the other end."""

    QUALITY = "quality"
    """Nobody is waiting. The most suitable model wins and distance is only a
    tiebreak. This is the flag that lets work leave the local machine."""


@dataclass(frozen=True, slots=True)
class Task:
    """What the caller needs, in the terms the router decides on.

    Every field except `kind` has a default, because a caller who knows only
    "this is a chat message" should not have to answer six questions to be
    routed. Unstated is not the same as unconstrained: an unknown
    `context_tokens` means the router cannot check it, and it says so rather
    than assuming it fits.
    """

    kind: TaskKind = TaskKind.CHAT
    priority: Priority = Priority.LATENCY
    needs_tools: bool = False
    context_tokens: int | None = None
    """How much context the request will actually need, if known."""

    model: str | None = None
    """Pin a specific model. The router still checks it is really there."""


@dataclass(frozen=True, slots=True)
class Route:
    """Where a task should go, and why.

    `reason` is not decoration. A route that cannot be explained cannot be
    debugged, and "why did it use the small model" is the first question anyone
    asks the first time an answer disappoints them.
    """

    node: Node
    model: Model
    reason: str

    @property
    def address(self) -> tuple[str, str]:
        """The pair a caller actually needs: which node, which model."""
        return (self.node.name, self.model.name)

    def __str__(self) -> str:
        return f"{self.model.name} on {self.node.name} ({self.reason})"
