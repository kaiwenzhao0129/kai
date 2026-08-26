"""Nodes, the models they serve, and how present they are."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class NodeStatus(StrEnum):
    ONLINE = "online"
    """Answered a probe, promptly, and is serving something."""

    DEGRADED = "degraded"
    """Answered, but is not a good bet: too slow, or serving nothing.

    Kept distinct from `offline` because the two need different responses. An
    offline node might come back on its own; a node answering in 900 ms with an
    empty model list is working exactly as configured and will stay that way
    until somebody changes something.
    """

    OFFLINE = "offline"
    """Did not answer. `error` says what happened."""

    UNKNOWN = "unknown"
    """Registered but never probed. Not the same as offline - nobody has looked."""


PRESENT: frozenset[NodeStatus] = frozenset({NodeStatus.ONLINE, NodeStatus.DEGRADED})
"""Statuses where the node did, in fact, answer."""

_RANK: dict[NodeStatus, int] = {
    NodeStatus.ONLINE: 0,
    NodeStatus.DEGRADED: 1,
    NodeStatus.UNKNOWN: 2,
    NodeStatus.OFFLINE: 3,
}


class Runtime(StrEnum):
    """A model server reachable over a network API.

    Not every brain provider is one. `echo` is an in-process adapter with no
    endpoint, no host and nothing to probe - it is a stub, not a machine - so it
    has no runtime here and produces no node. That is the honest answer rather
    than a fabricated always-online entry.
    """

    OLLAMA = "ollama"
    LM_STUDIO = "lm-studio"

    @classmethod
    def for_provider(cls, provider: str) -> Runtime | None:
        """The runtime a brain provider corresponds to, or `None` if it is not
        a networked one."""
        try:
            return cls(provider)
        except ValueError:
            return None


@dataclass(frozen=True, slots=True)
class Model:
    """A model a node reported. Reported, not configured.

    Everything here came back from the node itself. A model someone believes is
    installed and a model the node lists are different claims, and only the
    second one is worth routing to.
    """

    name: str
    capabilities: tuple[str, ...] = ()
    """What the node says it can do - `embedding`, `vision`, `tools`, `completion`.

    Ollama reports this per model. LM Studio reports a coarser `type`, which is
    normalised into the same vocabulary. An empty tuple means the node did not
    say, which is not the same as "cannot".
    """

    context_tokens: int | None = None
    size_bytes: int | None = None
    loaded: bool | None = None
    """Whether it is resident. `None` when the runtime does not say.

    Worth knowing because loading a 9.5 GB model over PCIe x2 costs ~50 s
    (`specs/model-stack.md`), which dwarfs any routing decision made above it.
    """


@dataclass(frozen=True, slots=True)
class Node:
    """One machine Kai could use, and what is currently true about it."""

    name: str
    base_url: str
    runtime: Runtime
    role: str = ""
    """Free text, for a human reading a status page."""

    status: NodeStatus = NodeStatus.UNKNOWN
    models: tuple[Model, ...] = field(default_factory=tuple)
    latency_ms: float | None = None
    last_seen: datetime | None = None
    """When it last answered - not when it was last probed. A node that has been
    failing for an hour keeps the timestamp of the last time it worked."""

    error: str | None = None

    @property
    def present(self) -> bool:
        return self.status in PRESENT

    @property
    def rank(self) -> tuple[int, float]:
        """Sort key: how present, then how close."""
        return (_RANK[self.status], self.latency_ms if self.latency_ms else 1e9)

    def serves(self, model: str) -> bool:
        """Whether this node reported that exact model.

        Matches the bare name too, so `qwen3:14b` finds a node that listed
        `qwen3:14b` and `llama3` finds `llama3:latest`. Tag-insensitive in one
        direction only: asking for a specific tag never matches a different one.
        """
        wanted = model.strip()
        for candidate in self.models:
            if candidate.name == wanted:
                return True
            if ":" not in wanted and candidate.name.split(":")[0] == wanted:
                return True
        return False

    def can(self, capability: str) -> bool:
        """Whether any model on this node claims the capability."""
        return any(capability in m.capabilities for m in self.models)
