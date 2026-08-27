"""What a task is allowed to do.

A task row names a key in this registry and supplies arguments. It never carries
code, and nothing here evaluates a string. That matters more than it looks:
after Module 13 a model can, indirectly, cause a task to be written, so "a task
can name arbitrary code" would mean "a model can run arbitrary code with one
level of indirection".

## The interesting action is `run_goal`

It hands a goal to the orchestrator, which means every gate still applies. A
scheduled run that wants to write **queues the writes and stops**, exactly as an
interactive one does, and a person approves them later at `/runs`.

That is the whole safety story for unattended operation, and it is worth stating
in one sentence: **unattended is not unsupervised.** Kai does the reading, the
reasoning and the proposing while nobody is watching, and the deciding still
waits for somebody who is.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from kai.errors import UnknownActionError
from kai.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Context:
    """The assembled Kai, handed to an action.

    A bag rather than arguments, for the reason `Recorder.evaluate` uses one: an
    action should be able to want something this module has never heard of
    without changing the signature everything else is written against.
    """

    parts: Mapping[str, Any]

    def need(self, name: str) -> Any:
        part = self.parts.get(name)
        if part is None:
            raise UnknownActionError(f"this action needs {name!r}, which is not wired")
        return part


Action = Callable[[Mapping[str, Any], Context], str]
"""Does the work and returns one line describing what happened, for the log."""


def noop(arguments: Mapping[str, Any], context: Context) -> str:
    """Does nothing, on purpose. For proving a schedule fires."""
    return str(arguments.get("detail", "nothing to do"))


def run_goal(arguments: Mapping[str, Any], context: Context) -> str:
    """Plan a goal and work it. Writes queue for approval rather than running."""
    goal = str(arguments.get("goal", "")).strip()
    if not goal:
        raise ValueError("run_goal needs a 'goal'")

    orchestrator = context.need("orchestrator")
    run = orchestrator.advance(orchestrator.start(goal).id)
    waiting = len(run.queued)
    tail = f", {waiting} write(s) awaiting approval" if waiting else ""
    return f"run #{run.id} {run.status.value}, {len(run.steps)} steps{tail}"


def refresh_nodes(arguments: Mapping[str, Any], context: Context) -> str:
    """Probe every machine and record what answered."""
    nodes = context.need("nodes")
    probed = nodes.refresh()
    present = [n.name for n in probed if n.present]
    return f"{len(present)}/{len(probed)} present: {', '.join(present) or 'none'}"


def self_check(arguments: Mapping[str, Any], context: Context) -> str:
    """Run the behavioural checks and report the tally."""
    recorder = context.need("recorder")
    results = recorder.evaluate(dict(context.parts), only=arguments.get("name"))
    tally: dict[str, int] = {}
    for result in results:
        tally[result.verdict.value] = tally.get(result.verdict.value, 0) + 1
    failed = [r.name for r in results if r.verdict.value == "fail"]
    summary = ", ".join(f"{n} {k}" for k, n in sorted(tally.items()))
    return summary + (f" - failing: {', '.join(failed)}" if failed else "")


def write_diary(arguments: Mapping[str, Any], context: Context) -> str:
    """Write any day that is still owed an entry."""
    from kai.backend import nightly

    written = nightly.catch_up(
        diary=context.need("diary"),
        memory=context.need("memory"),
        brain=context.need("brain"),
        personality=context.need("personality"),
    )
    return f"{written} entr{'y' if written == 1 else 'ies'} written"


BUILTIN: dict[str, Action] = {
    "noop": noop,
    "run_goal": run_goal,
    "refresh_nodes": refresh_nodes,
    "self_check": self_check,
    "write_diary": write_diary,
}


class Registry:
    """The actions a task may name."""

    def __init__(self, actions: Mapping[str, Action] | None = None) -> None:
        self._actions = dict(BUILTIN if actions is None else actions)

    def register(self, name: str, action: Action) -> None:
        self._actions[name] = action

    def get(self, name: str) -> Action:
        action = self._actions.get(name)
        if action is None:
            raise UnknownActionError(
                f"no action named {name!r}; known: {', '.join(sorted(self._actions))}"
            )
        return action

    def names(self) -> list[str]:
        return sorted(self._actions)

    def __contains__(self, name: str) -> bool:
        return name in self._actions
