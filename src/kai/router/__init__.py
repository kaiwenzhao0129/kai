"""Router - deciding which model, on which machine, answers a request.

**This module must not contain** prompting, execution, or transport. It names a
destination; the brain talks to it. It also, deliberately, contains no model:
asking a model which model to ask is a second inference on the latency path to
answer a question that rules answer exactly, and a route that cannot be
explained is a route that cannot be debugged.

## The ordering, and where it comes from

`docs/network.md` measured the local node at 1-17 ms and the second machine at
86-95 ms through a relay. So they are not peers, and the policy falls out of the
measurement rather than out of taste:

    Prefer the closest node that can do the job.
    Go further only when the near one cannot.

That is the whole latency story, and it needs no threshold constant to tune. A
caller who would rather wait for something better says `Priority.QUALITY`, and
then suitability leads and distance is only a tiebreak. Work leaves the local
machine because somebody asked for that, never by accident.

## What it will not do

Return a route it cannot stand behind. If nothing reported the capability, the
answer is `None` - not the nearest plausible model in the hope it copes. A
router that guesses turns "no vision model is installed" into a confusing answer
about an image nobody looked at.

Specification: `specs/12-router.md`
"""

from __future__ import annotations

from dataclasses import dataclass

from kai.logging import get_logger
from kai.nodes import Model, Node, Registry
from kai.router.models import Priority, Route, Task, TaskKind
from kai.router.rules import Rule, preference_index, rule_for

__all__ = [
    "Router",
    "Route",
    "Task",
    "TaskKind",
    "Priority",
    "Rule",
    "NAME",
    "SPEC",
]

NAME = "router"
SPEC = "specs/12-router.md"

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class _Candidate:
    node: Node
    model: Model
    preference: int

    @property
    def context(self) -> int:
        return self.model.context_tokens or 0


class Router:
    """Chooses a model and a machine for a task. Deterministically."""

    def __init__(self, registry: Registry) -> None:
        self._registry = registry

    def route(self, task: Task | TaskKind | None = None) -> Route | None:
        """The best destination for this task, or `None` if there isn't one."""
        options = self.alternatives(task)
        return options[0] if options else None

    def alternatives(self, task: Task | TaskKind | None = None) -> list[Route]:
        """Every acceptable destination, best first.

        A caller that fails over needs somewhere to go, and the second-best
        route is knowledge the router already has. Handing back only the winner
        would make a failing node into a dead end.
        """
        task = _as_task(task)
        rule = rule_for(task.kind)
        candidates = [
            _Candidate(
                node, model, preference_index(model.name, rule, model.capabilities)
            )
            for node in self._registry.present()
            for model in node.models
            if _admissible(node, model, task, rule)
        ]
        if not candidates:
            log.info(
                "no route for %s task%s",
                task.kind.value,
                f" pinned to {task.model!r}" if task.model else "",
            )
            return []

        candidates.sort(key=lambda c: _sort_key(c, task))
        return [Route(c.node, c.model, _explain(c, task, rule)) for c in candidates]

    def can(self, kind: TaskKind) -> bool:
        """Whether anything present can do this kind of work at all."""
        return self.route(Task(kind=kind)) is not None


def _as_task(task: Task | TaskKind | None) -> Task:
    """Accept a bare kind, because `router.route(TaskKind.CODING)` is what a
    caller with no other constraints actually wants to write."""
    if task is None:
        return Task()
    return Task(kind=task) if isinstance(task, TaskKind) else task


def _admissible(node: Node, model: Model, task: Task, rule: Rule) -> bool:
    """The hard filters. Every one of these is a reason the model cannot do it,
    as opposed to a reason it would be a worse choice."""
    if task.model is not None and not _matches(model.name, task.model):
        return False

    # A model that reported nothing is taken at its word rather than assumed
    # capable: routing embedding work to a model that never claimed to embed
    # produces a confident failure further down.
    if rule.requires and not all(cap in model.capabilities for cap in rule.requires):
        return False

    if task.needs_tools and "tools" not in model.capabilities:
        return False

    # Only when both numbers are known. An unknown context length is not
    # permission to assume it fits.
    return not (
        task.context_tokens is not None
        and model.context_tokens is not None
        and model.context_tokens < task.context_tokens
    )


def _matches(name: str, wanted: str) -> bool:
    """Same tag-insensitivity as `Node.serves`, and for the same reason."""
    if name == wanted:
        return True
    return ":" not in wanted and name.split(":")[0] == wanted


def _sort_key(candidate: _Candidate, task: Task) -> tuple:
    """Best first.

    The two priorities differ only in what leads. Under `LATENCY` the node comes
    first, so a merely adequate model on the local machine beats a better one
    across a relay. Under `QUALITY` suitability leads and the node is a
    tiebreak - which is the only way work ever leaves this machine.
    """
    size = candidate.model.size_bytes or 0
    # Size breaks the tie that context leaves. Two models with the same window
    # are not equally good, and which way "better" points depends on the work:
    # classification wants the cheapest thing that answers, everything else
    # wants the most capable thing that fits.
    fit = (
        (candidate.preference, size, -candidate.context)
        if rule_for(task.kind).prefer_small
        else (candidate.preference, -candidate.context, -size)
    )
    if task.priority is Priority.QUALITY:
        return (*fit, candidate.node.rank, candidate.model.name)
    return (candidate.node.rank, *fit, candidate.model.name)


def _explain(candidate: _Candidate, task: Task, rule: Rule) -> str:
    """One sentence, aimed at whoever is asking why this model answered."""
    node = candidate.node
    where = (
        f"{node.status.value} at {node.latency_ms:.0f}ms"
        if node.latency_ms
        else node.status.value
    )
    if task.model is not None:
        return f"pinned to {task.model}; {node.name} is {where}"
    if candidate.preference == 0 and rule.prefers:
        return f"best match for {rule.description}; {node.name} is {where}"
    lead = (
        "nearest node that can serve"
        if task.priority is Priority.LATENCY
        else "best available for"
    )
    return f"{lead} {rule.description}; {node.name} is {where}"
