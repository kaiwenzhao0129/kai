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

RESIDENT, RESIDENCY_UNSAID, COLD = 0, 1, 2
"""How much a model being loaded already is worth, best first.

Three values rather than two because `Model.loaded` has three states and
collapsing them loses the one that matters. A runtime that did not say might
have the model resident; one that said `false` certainly does not. Ranking
"unsaid" ahead of "cold" means an LM Studio node that reports nothing is not
punished for the reporting, only for being definitely cold.

The gap being sorted on is not small. Loading `qwen3:14b` on the second node
took **7.7 s** before it emitted a token, measured 2026-09-14, against 2 ms of
probe latency between the two machines. Residency outranks distance because the
numbers are three orders of magnitude apart.
"""


def residency_rank(loaded: bool | None) -> int:
    """`RESIDENT`, `RESIDENCY_UNSAID` or `COLD`."""
    if loaded is None:
        return RESIDENCY_UNSAID
    return RESIDENT if loaded else COLD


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
    vram_bytes: int | None = None
    """How much VRAM it is holding *now*. `None` unless it is loaded and the
    runtime said.

    Not the same as `size_bytes`, which is what it occupies on disk. A model can
    also be partly resident - Ollama reports `size_vram` below `size` when it has
    spilled to system memory - and the difference is the whole reason this is a
    separate number rather than an assumption.
    """

    loaded: bool | None = None
    """Whether it is resident. `None` when the runtime does not say.

    Worth knowing because loading a 9.5 GB model costs ~7 s
    (`specs/model-stack.md`), which dwarfs any routing decision made above it.
    """

    loaded_context: int | None = None
    """The context window the *resident* runner was loaded with, from Ollama's
    `/api/ps`. `None` unless loaded and reported.

    Not `context_tokens`, which is the most the model supports. Ollama reloads
    a model whenever a request asks for a different `num_ctx`, so a caller that
    wants to use what is loaded *without* reloading it must ask for exactly
    this.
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
    def status_rank(self) -> int:
        """How present, as a number. Online beats degraded beats unknown."""
        return _RANK[self.status]

    @property
    def latency_rank(self) -> float:
        """How close. A node that has never answered sorts last rather than
        first, which is why this is not `0.0` when unknown."""
        return self.latency_ms if self.latency_ms else 1e9

    @property
    def rank(self) -> tuple[int, float]:
        """Sort key: how present, then how close.

        Deliberately *not* residency-aware. This orders whole nodes for a status
        page, and residency is a property of one model on a node rather than of
        the node - two callers wanting different models get different answers
        from the same machine. Routing sorts with `residency_rank` on the
        candidate, in Module 12.
        """
        return (self.status_rank, self.latency_rank)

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

    @property
    def resident_bytes(self) -> int:
        """VRAM currently held by loaded models here, as far as the node said.

        This is **not** free capacity. Neither Ollama nor LM Studio reports how
        much the card has, so "what is free" cannot be computed and is not
        guessed at. What can be computed is what a new load would have to
        displace, which is this, and it is the number Module 12 ranks on.

        Zero when nothing was reported, which reads as "nothing known to be at
        risk" rather than "definitely empty" - see `docs/router.md` for why that
        asymmetry is the safe direction.
        """
        return sum(m.vram_bytes or 0 for m in self.models if m.loaded)

    def residency_for(
        self, *, model: str | None = None, capability: str | None = None
    ) -> int:
        """The best residency rank among the models that match, or
        `RESIDENCY_UNSAID` when nothing here matches at all.

        "Best" because a node holding any suitable model loaded can answer
        without a load, and which of several it picks is the brain's business.
        """
        ranks = [
            residency_rank(candidate.loaded)
            for candidate in self.models
            if (model is None or self._is(candidate.name, model))
            and (capability is None or capability in candidate.capabilities)
        ]
        return min(ranks, default=RESIDENCY_UNSAID)

    @staticmethod
    def _is(name: str, wanted: str) -> bool:
        """The tag-insensitivity `serves` documents, as one place."""
        wanted = wanted.strip()
        return name == wanted or (":" not in wanted and name.split(":")[0] == wanted)
