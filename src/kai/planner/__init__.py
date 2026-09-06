"""Planner - turns a goal into structured, trackable steps.

**This module must not contain** language-model logic. The planner is separate
from the model: it decides what a plan *is* - ordered steps, each with a state
that persists - and never decides what the steps should say. Drafting them is
done by a `drafter` the caller supplies, exactly as memory takes a summariser.

## How planning differs from chatting

A chat turn is stateless and gone. A plan is a record that outlives the
conversation, the process, and the machine being switched off:

| | chat | plan |
|---|---|---|
| lifetime | one exchange | until finished or abandoned |
| state | none | every step has one |
| resumable | no | `next_step` answers "where was I" |
| audit | the transcript | what was done, skipped, blocked, and why |

That is the whole point. "Prepare for my UCSD move" is not a question with an
answer; it is a thing with a middle, which someone has to still be holding a
week later.

Specification: `specs/07-planner.md`
"""

from __future__ import annotations

import builtins
import re
from collections.abc import Callable

from kai.config import Config, MemoryConfig
from kai.errors import PlanNotFoundError
from kai.logging import get_logger
from kai.planner.models import Plan, PlanStatus, Step, StepStatus
from kai.planner.store import Store

__all__ = [
    "Planner",
    "Plan",
    "Step",
    "PlanStatus",
    "StepStatus",
    "Drafter",
    "NAME",
    "SPEC",
]

NAME = "planner"
SPEC = "specs/07-planner.md"

log = get_logger(__name__)

Drafter = Callable[[str], str]
"""Turns a goal into text listing steps. Supplied by the caller; the backend
wires the brain in. The planner never imports it."""

MAX_STEPS = 20
MIN_GOAL_LENGTH = 5

_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s*")


def parse_steps(text: str, limit: int = MAX_STEPS) -> list[str]:
    """Pull a step list out of model prose.

    Models rarely return a clean list. They add preamble ("Here is a plan:"),
    a sign-off ("Good luck!"), and blank lines. Rather than demand JSON and
    fail when it is malformed, prefer the lines that are explicitly marked as
    list items and ignore everything else.

    Only if nothing is marked - a model that answered with a bare list - is
    every non-empty line taken instead.
    """
    marked: list[str] = []
    unmarked: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        stripped = _BULLET.sub("", line).strip()
        if not stripped:
            continue
        if stripped != line:
            marked.append(stripped[:500])
        else:
            unmarked.append(stripped[:500])

    chosen = marked or unmarked
    # A trailing colon means it introduced something rather than being a step.
    chosen = [step for step in chosen if not step.endswith(":")]
    return chosen[:limit]


class Planner:
    """Owns plans. Knows nothing about how steps are worded."""

    def __init__(self, store: Store) -> None:
        self._store = store

    @classmethod
    def from_config(cls, config: Config | MemoryConfig) -> Planner:
        # Shares the memory database file on purpose; see store.py.
        section = config.memory if isinstance(config, Config) else config
        return cls(Store(section.path))

    @classmethod
    def in_memory(cls) -> Planner:
        return cls(Store(":memory:"))

    def close(self) -> None:
        self._store.close()

    # -- creating ---------------------------------------------------------

    def create(
        self, goal: str, steps: list[str], conversation_id: int | None = None
    ) -> Plan:
        goal = goal.strip()
        if len(goal) < MIN_GOAL_LENGTH:
            raise ValueError(f"goal is too short to plan: {goal!r}")
        cleaned = [step.strip() for step in steps if step.strip()][:MAX_STEPS]
        if not cleaned:
            raise ValueError("a plan needs at least one step")
        plan_id = self._store.create_plan(goal, cleaned, conversation_id)
        log.info("created plan #%s with %d steps", plan_id, len(cleaned))
        return self.get(plan_id)

    def draft(
        self, goal: str, drafter: Drafter, conversation_id: int | None = None
    ) -> Plan:
        """Create a plan whose steps a model proposed.

        The planner still decides what a plan is, how many steps are allowed,
        and that they are stored as discrete resumable items. The model only
        supplies wording - and if it returns nothing usable, that is an error
        rather than an empty plan.
        """
        steps = parse_steps(drafter(goal))
        if not steps:
            raise ValueError("the drafter produced no usable steps")
        return self.create(goal, steps, conversation_id)

    # -- reading ----------------------------------------------------------

    def get(self, plan_id: int) -> Plan:
        plan = self._store.get_plan(plan_id)
        if plan is None:
            raise PlanNotFoundError(f"no plan with id {plan_id}")
        return plan

    def list(
        self,
        *,
        status: PlanStatus | None = PlanStatus.ACTIVE,
        limit: int = 20,
        conversation_id: int | None = None,
        scoped: bool = False,
    ) -> builtins.list[Plan]:
        """Plans, newest first.

        `scoped` narrows to one conversation's work *plus* work belonging to no
        conversation - see `Store.list_plans`. Off by default so that every
        existing caller, and anything listing plans for a person to read, still
        sees all of them.
        """
        return self._store.list_plans(status, limit, conversation_id, scoped)

    # -- advancing --------------------------------------------------------

    def set_step(
        self,
        step_id: int,
        status: StepStatus,
        notes: str | None = None,
    ) -> Plan:
        plan_id = self._store.set_step(step_id, status, notes)
        if plan_id is None:
            raise PlanNotFoundError(f"no step with id {step_id}")
        plan = self.get(plan_id)

        # Finishing the last step finishes the plan. Making someone close it
        # by hand is how a system ends up full of plans that are actually done.
        if plan.status is PlanStatus.ACTIVE and plan.next_step is None:
            self._store.set_plan_status(plan.id, PlanStatus.DONE)
            log.info("plan #%s complete", plan.id)
            return self.get(plan.id)
        return plan

    def add_step(self, plan_id: int, description: str) -> Plan:
        """Append a step. Plans change as you learn what they involve."""
        description = description.strip()
        if not description:
            raise ValueError("a step needs a description")
        if self._store.add_step(plan_id, description) is None:
            raise PlanNotFoundError(f"no plan with id {plan_id}")
        # A plan that gained work is no longer done.
        plan = self.get(plan_id)
        if plan.status is PlanStatus.DONE:
            self._store.set_plan_status(plan_id, PlanStatus.ACTIVE)
            return self.get(plan_id)
        return plan

    def set_status(self, plan_id: int, status: PlanStatus) -> Plan:
        if not self._store.set_plan_status(plan_id, status):
            raise PlanNotFoundError(f"no plan with id {plan_id}")
        return self.get(plan_id)

    def summarise(self, plan: Plan) -> str:
        """One line, for putting a plan in front of a model or a person."""
        done, total = plan.progress
        nxt = plan.next_step
        tail = f" Next: {nxt.description}" if nxt else ""
        return f"{plan.goal} [{plan.status.value}, {done}/{total}].{tail}"
