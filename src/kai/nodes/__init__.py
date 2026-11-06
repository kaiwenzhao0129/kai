"""Nodes - which machines Kai could use, and which are actually there.

**This module must not contain** model selection, prompting, or execution. It
answers "what exists and is it up"; deciding what to send where is Module 12,
and sending it is the brain's job. Keeping those apart is what stops "which
machine" and "which model" becoming one tangle that can only be reasoned about
as a whole.

## What the registry can promise

That a node answered a listing endpoint within the last probe, in under two
seconds, and reported these models. That is all, and it is deliberately less
than "this node will serve your request" - the model may be unloaded, the
machine may go down between the probe and the call, and the only honest thing
to do about either is to be quick to notice.

What it will not do is offer a node it has no evidence for. `best_for` returns
`None` rather than a plausible guess, because a registry that names a node which
then fails is worse than no registry at all.

## The interesting case is the offline one

`docs/network.md` measured it: the second node sits behind a different public
IP, the runtime reaches it only through a relay at ~90 ms, and nothing is
listening on it. So the normal state of this registry is one node up and one
node down, and everything here is built for that rather than surprised by it.

    Gaming PC OFFLINE  →  Kai continues  →  Venus is the fallback

Specification: `specs/11-nodes.md`
"""

from __future__ import annotations

import builtins
import threading
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime

from kai.config import Config
from kai.errors import NodeNotFoundError
from kai.logging import get_logger
from kai.nodes.models import (
    COLD,
    PRESENT,
    RESIDENCY_UNSAID,
    RESIDENT,
    Model,
    Node,
    NodeStatus,
    Runtime,
    residency_rank,
)
from kai.nodes.probes import (
    DEGRADED_ABOVE_MS,
    TIMEOUT_SECONDS,
    Probe,
    endpoint_label,
    probe,
)

__all__ = [
    "Registry",
    "Node",
    "NodeStatus",
    "Runtime",
    "Model",
    "Probe",
    "PRESENT",
    "RESIDENT",
    "RESIDENCY_UNSAID",
    "COLD",
    "residency_rank",
    "NAME",
    "SPEC",
]

NAME = "nodes"
SPEC = "specs/11-nodes.md"

log = get_logger(__name__)

Prober = Callable[[Runtime, str, float], Probe]
"""Health-checks one node. Injected so tests never touch a network."""


class Registry:
    """Every node Kai knows about, and how present each one is."""

    def __init__(
        self,
        nodes: Iterable[Node] = (),
        prober: Prober = probe,
        timeout: float = TIMEOUT_SECONDS,
        degraded_above_ms: float = DEGRADED_ABOVE_MS,
    ) -> None:
        self._nodes: dict[str, Node] = {node.name: node for node in nodes}
        self._prober = prober
        self._timeout = timeout
        self._degraded_above_ms = degraded_above_ms
        self._lock = threading.RLock()

    @classmethod
    def from_config(cls, config: Config, **kwargs) -> Registry:
        """Build from configuration, including the node Kai is running on.

        The local node is derived from the brain settings rather than declared
        again. Kai always knowing about itself is not something that should
        depend on somebody remembering to write it down twice, and a registry
        whose first entry can disagree with the brain is a bug waiting.
        """
        local_name = config.nodes.local_name
        runtime = Runtime.for_provider(config.brain.provider)
        if runtime is None:
            # An in-process adapter is not a machine. Registering one would put
            # a node in the list that no probe can reach and no caller can use.
            log.info(
                "brain provider %r is not a networked runtime; no local node",
                config.brain.provider,
            )
            local = None
        else:
            local = Node(
                name=local_name,
                base_url=config.brain.base_url,
                runtime=runtime,
                role="local runtime",
            )

        # A remote entry may not take the local node's name. Configuration that
        # shadows the machine Kai is running on is a mistake every time.
        remote = [
            Node(
                name=spec.name,
                base_url=spec.base_url,
                runtime=Runtime(spec.runtime),
                role=spec.role,
            )
            for spec in config.nodes.remote
            if local is None or spec.name != local_name
        ]
        return cls([local, *remote] if local else remote, **kwargs)

    # -- reading ----------------------------------------------------------

    def get(self, name: str) -> Node:
        with self._lock:
            node = self._nodes.get(name)
        if node is None:
            raise NodeNotFoundError(f"no node named {name!r}")
        return node

    def list(self) -> builtins.list[Node]:
        """Every node, most usable first."""
        with self._lock:
            return sorted(self._nodes.values(), key=lambda n: n.rank)

    def present(self) -> builtins.list[Node]:
        """Only the nodes that answered, most usable first."""
        return [node for node in self.list() if node.present]

    # -- registering ------------------------------------------------------

    def register(self, node: Node) -> Node:
        """Add or replace a node. Does not probe it - `refresh` does that."""
        with self._lock:
            self._nodes[node.name] = node
        log.info(
            "registered node %s (%s at %s)",
            node.name,
            node.runtime,
            endpoint_label(node.base_url),
        )
        return node

    def forget(self, name: str) -> bool:
        with self._lock:
            return self._nodes.pop(name, None) is not None

    # -- health -----------------------------------------------------------

    def refresh(self, name: str | None = None) -> builtins.list[Node]:
        """Probe one node, or every node, and record what came back.

        Sequential on purpose. The probe timeout is two seconds and the
        realistic node count is two, so the worst case is four seconds and a
        thread pool would be machinery guarding nothing. If the count ever
        reaches a dozen this is the line to change.
        """
        targets = [self.get(name)] if name is not None else self.list()
        return [self._refresh_one(node) for node in targets]

    def _refresh_one(self, node: Node) -> Node:
        result = self._prober(node.runtime, node.base_url, self._timeout)
        updated = self._apply(node, result)
        with self._lock:
            # Only if it is still registered: a node forgotten while its probe
            # was in flight must not be resurrected by the answer arriving.
            if node.name in self._nodes:
                self._nodes[node.name] = updated
        if updated.status is not node.status:
            log.info(
                "node %s %s -> %s%s",
                node.name,
                node.status.value,
                updated.status.value,
                f" ({updated.error})" if updated.error else "",
            )
        return updated

    def _apply(self, node: Node, result: Probe) -> Node:
        from dataclasses import replace

        if not result.ok:
            # last_seen is deliberately preserved. "Down, and it was fine an
            # hour ago" and "down, and never once answered" are different
            # situations and only one of them is worth waiting out.
            return replace(
                node,
                status=NodeStatus.OFFLINE,
                latency_ms=None,
                error=result.error,
            )

        slow = result.latency_ms is not None and (
            result.latency_ms > self._degraded_above_ms
        )
        empty = not result.models
        status = NodeStatus.DEGRADED if (slow or empty) else NodeStatus.ONLINE
        return replace(
            node,
            status=status,
            models=result.models,
            latency_ms=result.latency_ms,
            last_seen=datetime.now(UTC),
            error="serving no models" if empty else None,
        )

    # -- choosing ---------------------------------------------------------

    def best_for(
        self,
        *,
        capability: str | None = None,
        model: str | None = None,
        exclude: Sequence[str] = (),
    ) -> Node | None:
        """The most usable node that can do the job, or `None`.

        `None` is a real answer and callers must handle it. Returning a node
        that cannot serve the request, on the grounds that some answer is better
        than none, converts a clear failure here into a confusing one later.

        Ordering is how present, then **whether it already holds a suitable
        model**, then **how much a load would displace**, then how close.

        Residency sits above distance because the two are not comparable
        quantities: on 2026-09-14 the two machines measured 2 ms apart and a
        cold start cost 7.7 s, so preferring the nearer cold node would trade
        three orders of magnitude for one. Displacement sits between them
        because evicting a resident model charges the *next* caller a reload
        they did not ask for.

        A degraded node still loses to an online one whatever it is holding. A
        model in VRAM on a machine that is swapping is not a bargain.
        """
        skip = set(exclude)
        eligible = [
            node
            for node in self.present()
            if node.name not in skip
            and (model is None or node.serves(model))
            and (capability is None or node.can(capability))
        ]
        if not eligible:
            return None

        def order(node: Node) -> tuple[int, int, int, float]:
            residency = node.residency_for(model=model, capability=capability)
            # Nothing is displaced by a model that is already there.
            displaced = 0 if residency == RESIDENT else node.resident_bytes
            return (node.status_rank, residency, displaced, node.latency_rank)

        return min(eligible, key=order)

    def fallback_for(self, failed: str, **criteria) -> Node | None:
        """The next best node after one has let you down."""
        return self.best_for(exclude=(failed,), **criteria)
