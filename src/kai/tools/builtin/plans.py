"""Noticing that a request is a thing with a middle.

`docs/planner.md` draws the distinction this tool exists for: *"Prepare for my
UCSD move" is not a question with an answer. It is a thing with a middle.* Kai
has been able to hold things with middles since Module 7, and a conversation had
no way to reach any of it - `routes/chat.py` mentions neither the planner nor
the orchestrator, so a request like that got one paragraph and the machinery to
do better was reachable only by somebody who already knew to `POST /runs`.

## Why this is a tool rather than a detector

The alternative is to decide, for every incoming message, whether it is
plan-shaped. That is either a regex over English - which misfires on every
question containing the word "first" - or a second model call on the latency
path, which `kai/router/__init__.py` refuses on the record.

As a tool, the question is asked only by a model already reasoning about the
request, and only when it thinks the answer is yes. A turn that is not
plan-shaped never pays for asking whether it is.

## Why it is READ

It **starts nothing.** A plan is inert: ordered rows with a state column, no
run, no step, nothing executed and nothing scheduled. Creating one changes
nothing outside Kai's own database, which is what makes this a proposal rather
than an action - and is why it can run inside the agent loop, which runs READ
tools only.

Starting the plan is `POST /runs`, unchanged, by a person. Module 25 does not
widen what Kai may do unattended; it lets Kai ask.

Specification: `specs/25-agent-loop.md`
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from kai.errors import ToolInputError
from kai.logging import get_logger
from kai.tools.base import Parameter, Permission, Result

log = get_logger(__name__)

DRAFT_PROMPT = (
    "Break this goal into a short numbered list of concrete steps, one per "
    "line, no commentary: "
)


class ProposePlan:
    """Draft a plan for a multi-step goal, and start none of it."""

    name = "propose_plan"
    description = (
        "Draft a plan for a request that needs several steps over time, such as "
        "preparing for a move or setting something up. Stores the plan and "
        "starts nothing: the user decides whether to run it. Use this instead "
        "of answering when the request is a project rather than a question."
    )
    permission = Permission.READ
    parameters = (
        Parameter(
            name="goal",
            description="The goal to plan for, in one sentence.",
            required=True,
        ),
    )

    def __init__(self, planner: Any, drafter: Callable[[str], str]) -> None:
        self._planner = planner
        self._drafter = drafter
        """Resolved when called rather than when built.

        The interface is composed after the tool registry - it needs the tools -
        so a tool that needs the interface has to reach it late. A callable is
        the smallest thing that expresses that, and it keeps this module from
        importing the backend, which it must not."""

    def run(self, arguments: Mapping[str, Any]) -> Result:
        goal = str(arguments.get("goal") or "").strip()
        if not goal:
            raise ToolInputError("propose_plan needs a goal to plan for")

        # Which conversation asked, when one did. Read from the ambient turn
        # rather than taken as an argument: the model must not be able to name a
        # conversation it was not in, and this is a fact about the request.
        from kai.backend.interface import current_conversation

        plan = self._planner.draft(goal, self._drafter, current_conversation.get())
        steps = [step.description for step in plan.steps]
        log.info("proposed plan #%s for %r in %d steps", plan.id, goal, len(steps))

        numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, start=1))
        return Result(
            tool=self.name,
            ok=True,
            # Written for the model to relay accurately. It has to say two
            # things at once - here is the plan, and nothing has happened yet -
            # because a model told only the first will describe the move as
            # being under way.
            output=(
                f"Drafted plan #{plan.id} for {goal!r} in {len(steps)} steps. "
                f"NOTHING HAS BEEN STARTED and no step has run; the plan is "
                f"stored for the user to approve. Show them the steps and ask "
                f"whether to start it.\n\n{numbered}"
            ),
            data={
                "plan_id": plan.id,
                "goal": plan.goal,
                "steps": steps,
                "conversation_id": plan.conversation_id,
            },
        )


def plan_tools(planner: Any, drafter: Callable[[str], str] | None) -> tuple:
    """The planning tool, when there is something to draft with.

    Registered separately from `builtin_tools` for the reason `vision_tools` is:
    a tool that cannot work is noise in the registry, and after Module 14 it is
    noise occupying one of the twelve slots a prompt gets offered.
    """
    if planner is None or drafter is None:
        return ()
    return (ProposePlan(planner, drafter),)
