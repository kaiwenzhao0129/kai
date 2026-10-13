"""Router - deciding which model, on which machine, answers a request.

**This module must not contain** prompting, execution, or transport. It names a
destination; the brain talks to it. It also, deliberately, contains no model:
asking a model which model to ask is a second inference on the latency path to
answer a question that rules answer exactly, and a route that cannot be
explained is a route that cannot be debugged.

## The ordering, and where it comes from

    Prefer the node that can do the job and already has the model loaded.
    Between equals, prefer the closest.

Still no threshold constant to tune, and still from measurement rather than
taste - but the measurement changed on 2026-09-14 and took the old rule with it.

It used to read *prefer the closest node*, which was written when
`docs/network.md` measured the local node at 1-17 ms and the second machine at
86-95 ms through a relay. The second machine then moved into the same house.
Both now answer a probe in low single-digit milliseconds, the remote one won six
of eight refreshes, and "closest" had become a coin toss. Worse, it was tossing
for the wrong stake: a cold start on the other machine cost **7.7 s**, against
**2 ms** of distance between them. Sorting on the smaller number while ignoring
the larger one is not a preference, it is an oversight.

So residency sits above distance, and both sit below being present at all - a
model in VRAM on a node that is swapping is not a bargain. A caller who would
rather wait for something better still says `Priority.QUALITY`, and then
suitability leads and the machine is a tiebreak.

## What a probe cannot see, and is therefore not sorted on

The full hierarchy `specs/phase-5.md` asks for is
*capability → residency → VRAM available → workload → latency → load*. Three of
those exist here. The other two do not, and are absent rather than guessed:
neither Ollama nor LM Studio reports free VRAM or queue depth, so there is no
measurement to order by. Inventing one - estimating free VRAM from model sizes,
say - would produce a number that looks like evidence and is not. When a runtime
starts reporting either, it belongs between residency and latency.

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
from kai.nodes import Model, Node, Registry, residency_rank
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

    # Some machines have a deliberately narrow job. In particular, the
    # Gaming PC is currently the vision satellite: even a general completion
    # model installed there must not pull chat away from Venus's 3080.
    if node.role in {"vision-only", "vision-deep"} and task.kind is not TaskKind.VISION:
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

    The two priorities differ only in what leads. Under `LATENCY` the machine
    comes first - present, then holding the model, then near - so a merely
    adequate model that is already loaded beats a better one that is not. Under
    `QUALITY` suitability leads and the machine is a tiebreak, which is the only
    way work ever leaves this one deliberately.

    Residency is ranked between status and distance in both. See the module
    docstring for the measurements that put it there.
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
    node = candidate.node
    where = (
        node.status_rank,
        residency_rank(candidate.model.loaded),
        _displacement(candidate),
        node.latency_rank,
    )
    if task.priority is Priority.QUALITY:
        return (*fit, *where, candidate.model.name)
    # An avoided model - a vision model for chat - leads the key even here.
    # `Rule.avoids_capabilities` promises it is "never preferred when it is
    # not" all there is, and ranking residency first broke that promise: on
    # 2026-09-27 the self-check had loaded `qwen2.5vl:7b` on the 3080, so a
    # *loaded* vision model beat a cold `qwen3:14b` and answered every chat
    # message - holding itself resident by doing so. Among suitable models,
    # residency still decides.
    avoided = candidate.preference > len(rule_for(task.kind).prefers)
    return (avoided, *where, *fit, candidate.model.name)


def _displacement(candidate: _Candidate) -> int:
    """VRAM this choice would have to evict, in bytes. Lower is better.

    Zero when the model is already loaded: nothing moves, so nothing is at risk.
    Otherwise it is everything that node is currently holding, because a load
    that does not fit evicts by least-recently-used and the router cannot see
    which. Treating all of it as at risk is the conservative reading.

    **This is displacement, not free VRAM.** No runtime reports card capacity,
    so "will it fit" is unanswerable; "how much is in the way" is not. The
    difference matters in one direction only, and it is the safe one: a node
    that reported nothing scores zero and looks attractive, which is the same
    treatment an genuinely empty node gets. A wrong guess here costs a reload,
    not a wrong answer.

    It is ranked *below* residency on purpose. Already having the model beats
    having room for it, every time.
    """
    return 0 if candidate.model.loaded else candidate.node.resident_bytes


def _explain(candidate: _Candidate, task: Task, rule: Rule) -> str:
    """One sentence, aimed at whoever is asking why this model answered."""
    node = candidate.node
    where = (
        f"{node.status.value} at {node.latency_ms:.0f}ms"
        if node.latency_ms
        else node.status.value
    )
    # Say whether it has to load first. "Why that machine" is the question this
    # sentence exists for, and since 2026-09-14 residency is usually the answer.
    if candidate.model.loaded is True:
        where = f"{where}, already holding it"
    elif candidate.model.loaded is False:
        displaced = candidate.node.resident_bytes
        where = (
            f"{where}, would load it over {displaced / 1e9:.1f} GB"
            if displaced
            else f"{where}, would load it first"
        )
    if task.model is not None:
        return f"pinned to {task.model}; {node.name} is {where}"
    if candidate.preference == 0 and rule.prefers:
        return f"best match for {rule.description}; {node.name} is {where}"
    lead = (
        # "nearest" until 2026-09-14, when residency was ranked above distance
        # and the nearest node stopped being the one that answers soonest.
        "soonest node that can serve"
        if task.priority is Priority.LATENCY
        else "best available for"
    )
    return f"{lead} {rule.description}; {node.name} is {where}"
