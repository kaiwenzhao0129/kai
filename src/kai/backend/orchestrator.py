"""Driving a run: plan, work the steps, hold the writes, apply what was approved.

`kai/orchestrator/` owns what a run *is*. This owns what makes one move, because
moving requires the brain, the tool manager and the planner at once - and
composing modules is the backend's job (`docs/architecture.md`), which is why
`agent.py` and `nightly.py` live here too.

## The pass

A run works its plan to the end in one pass, collecting every write it wants to
make and executing none of them. Only then does it stop and show the batch. That
is the whole reason to batch: fourteen deletions should cost one decision, not
fourteen, and a person deciding needs to see all fourteen at once to notice that
the thirteenth is wrong.

## What that costs, stated plainly

Later steps cannot observe earlier writes, because the writes have not happened
yet. A plan that creates a folder in step 2 and fills it in step 3 will reason
in step 3 about a folder that does not exist. The model is told this in as many
words (`agent.QUEUED_NOTICE`), which is honest but not a fix.

The mitigation is that approval does not have to end the run. If the plan still
has pending steps when the batch is approved - because the step budget ran out -
the run resumes and those steps *do* see the applied changes. Plans with a
write-then-read dependency should be split at that boundary. Doing it
automatically means the orchestrator deciding what a dependency is, which needs
a step model that says so, and this one does not.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from kai.backend import agent
from kai.backend.agent import WritePolicy
from kai.backend.interface import Interface, Question
from kai.brain import Brain, Message
from kai.errors import PlanNotFoundError, ToolError
from kai.logging import get_logger
from kai.observability import trace
from kai.orchestrator import (
    MAX_STEPS_PER_RUN,
    ProposalState,
    Run,
    Runs,
    RunStatus,
)
from kai.planner import Plan, Planner, StepStatus
from kai.router import TaskKind
from kai.tools import ToolManager

log = get_logger(__name__)

SYSTEM_PROMPT = (
    "You are working through one step of a plan, not having a conversation. "
    "Use the tools available to establish facts rather than guessing. When the "
    "step is finished, state plainly what you found or did, in one short "
    "paragraph. Do not describe the plan back; do not ask questions."
)

MAX_ANSWER_CHARS = 2000
"""How much of a step's answer is carried into later steps.

A run of twenty steps that passes every answer forward in full re-sends its own
history twenty times, and the last step arrives with a prompt mostly made of
itself. `brain/budget.py` would trim that safely, but silently - and the thing
it would trim first is the oldest step, which is often the one establishing
what the run is even about.
"""


def _fingerprint(tool: str, arguments: Mapping[str, Any]) -> tuple:
    """Identify a write by what it would do, not by which step proposed it."""
    return (tool, tuple(sorted((str(k), str(v)) for k, v in arguments.items())))


class Orchestrator:
    """Runs plans. Owns no state of its own - `Runs` and `Planner` hold it all."""

    def __init__(
        self,
        brain: Brain,
        tools: ToolManager,
        planner: Planner,
        runs: Runs,
        max_steps: int = MAX_STEPS_PER_RUN,
        interface: Interface | None = None,
    ) -> None:
        self._brain = brain
        self._tools = tools
        self._planner = planner
        self._runs = runs
        self._max_steps = max_steps
        self._interface = interface
        """The one door. Optional so an orchestrator can still be built with a
        brain alone - every test that predates Module 22 does, and a run without
        one behaves exactly as it did before.

        Module 22 gave this class a selector and used it for step execution
        only, so drafting a plan and working a step - two calls in one class -
        answered "which model" differently and nothing said why. Module 24 sends
        both through here."""

    # -- starting ---------------------------------------------------------

    def start(self, goal: str) -> Run:
        """Draft a plan for the goal and open a run against it.

        The plan is drafted, not executed, here. A caller that wants to see the
        steps before anything happens can stop after this and call `advance`
        later - which is also what makes a run resumable rather than a single
        blocking call.
        """
        # The trace is minted *before* the plan is drafted, because that draft
        # is the generation that answers "why did Kai do this" and it happens
        # before a run id exists. A key derived from the id could never cover
        # it; a key minted first covers everything.
        trace_id = trace.new_id("run")
        with trace.scope(trace_id):
            plan = self._planner.draft(goal, self._draft)
            log.info("run planning %r into %d steps", goal, len(plan.steps))
            return self._runs.start(goal, plan.id, trace=trace_id)

    def _draft(self, goal: str) -> str:
        """Turn a goal into steps.

        `REASONING`, stated rather than guessed: Module 12's rules send this to
        the strongest model that fits, which is the opposite of where they send
        the summarising that used to share its destination.
        """
        prompt = (
            f"Break this goal into a short numbered list of concrete steps, one "
            f"per line, no commentary: {goal}"
        )
        if self._interface is None:
            return self._brain.ask(prompt)
        return self._interface.text(prompt, kind=TaskKind.REASONING)

    # -- working ----------------------------------------------------------

    def advance(self, run_id: int) -> Run:
        """Work the plan until it needs a person, runs out of steps, or fails."""
        with trace.scope(self._runs.get(run_id).trace or f"run:{run_id}"):
            return self._advance(run_id)

    def _advance(self, run_id: int) -> Run:
        run = self._runs.get(run_id)
        if run.finished or run.status is RunStatus.AWAITING_APPROVAL:
            return run

        try:
            plan = self._planner.get(run.plan_id)
        except PlanNotFoundError as exc:
            return self._runs.finish(run.id, RunStatus.BLOCKED, f"plan missing: {exc}")

        collected: list[dict[str, Any]] = []
        already: set[tuple] = set()
        executed_here = 0

        while (step := plan.next_step) is not None:
            if executed_here >= self._max_steps:
                log.warning("run #%s hit its step budget", run.id)
                self._runs.queue(run.id, collected)
                reloaded = self._runs.get(run.id)
                if reloaded.status is RunStatus.AWAITING_APPROVAL:
                    return reloaded
                return self._runs.finish(run.id, RunStatus.BLOCKED, "step_budget")

            # Chosen against the step, not the goal: a plan to tidy a media
            # library has one step that reads files and another that writes a
            # summary, and they do not need the same tools - nor, once Module 22
            # routes them, the same model.
            selecting = f"{plan.goal} {step.description}"
            outcome = self._work(
                selecting,
                self._messages(plan, step.description),
            )
            answer = (outcome.completion.text or "").strip()
            for proposal in outcome.proposals:
                # The agent loop deduplicates within one step. A run spans
                # several, and a model that describes the same write in step 4
                # and again in step 5 would otherwise put it in front of a
                # person twice - who would then have to work out whether two
                # identical deletions means one file or two.
                key = _fingerprint(proposal.tool, proposal.arguments)
                if key in already:
                    log.info(
                        "run #%s: %s already queued with these arguments",
                        run.id,
                        proposal.tool,
                    )
                    continue
                already.add(key)
                collected.append(proposal.as_dict())

            self._runs.record_step(
                run.id,
                position=step.position,
                description=step.description,
                answer=answer[:MAX_ANSWER_CHARS],
                tools_used=tuple(e["tool"] for e in outcome.executed),
                stopped=outcome.stopped,
            )
            self._planner.set_step(step.id, StepStatus.DONE, notes=answer[:500])
            executed_here += 1
            plan = self._planner.get(run.plan_id)

        # The plan is worked through. Anything it wants to change is now one
        # batch, and the person deciding sees all of it or none of it.
        self._runs.queue(run.id, collected)
        reloaded = self._runs.get(run.id)
        if reloaded.status is RunStatus.AWAITING_APPROVAL:
            return reloaded
        return self._runs.finish(run.id, RunStatus.DONE, "complete")

    def _work(self, selecting: str, messages: list[Message]) -> agent.AgentOutcome:
        """One step's agent loop, on whichever model this step routes to.

        A step needs tools by definition - that is what a step is - so the task
        says so, and the router will not offer a model that cannot call them.
        Without a selector this is the plain call it always was.
        """
        if self._interface is None:
            return agent.run(
                self._brain,
                self._tools,
                messages,
                write_policy=WritePolicy.COLLECT,
                select_for=selecting,
            )

        answer = self._interface.answer(
            Question(
                prompt=messages[-1].content,
                system=messages[0].content if messages[0].role == "system" else None,
                use_tools=True,
                write_policy=WritePolicy.COLLECT,
                select_for=selecting,
            )
        )
        log.info("step ran on %s: %s", answer.completion.model, answer.selection.reason)
        return agent.AgentOutcome(
            completion=answer.completion,
            messages=[],
            executed=answer.executed,
            pending=answer.pending,
            proposals=answer.proposals,
            stopped=answer.stopped,
        )

    def _messages(self, plan: Plan, step: str) -> list[Message]:
        """What the model sees for one step: the goal, what is known, the step.

        Deliberately not the whole conversation. A step is a unit of work, and
        the useful context is what earlier steps established - not how they were
        worded.
        """
        known = [
            f"- {s.description}: {s.notes}"
            for s in plan.steps
            if s.status is StepStatus.DONE and s.notes
        ]
        context = "\n".join(known) if known else "(nothing yet)"
        return [
            Message(role="system", content=SYSTEM_PROMPT),
            Message(
                role="user",
                content=(
                    f"Overall goal: {plan.goal}\n\n"
                    f"Already established:\n{context}\n\n"
                    f"Your step now: {step}"
                ),
            ),
        ]

    # -- approving --------------------------------------------------------

    def approve(self, run_id: int, approved: Sequence[int]) -> Run:
        """Apply the writes a person approved, reject the rest, then carry on.

        `approved` is a list of proposal ids. Anything queued and not named is
        rejected, because "I approved these three" and "I said nothing about the
        other eleven" must not mean the same thing as leaving them pending
        forever.

        Each approved write is executed by handing the manager back its own
        token. The manager re-checks the tool, re-checks the fingerprint against
        these exact arguments, and consumes the token. Nothing here can approve
        anything; it can only present a confirmation that was already issued.
        """
        with trace.scope(self._runs.get(run_id).trace or f"run:{run_id}"):
            return self._approve(run_id, approved)

    def _approve(self, run_id: int, approved: Sequence[int]) -> Run:
        run = self._runs.get(run_id)
        if run.status is not RunStatus.AWAITING_APPROVAL:
            log.info("run #%s is %s; nothing to approve", run.id, run.status.value)
            return run

        wanted = set(approved)
        for proposal in run.queued:
            if proposal.id not in wanted:
                # Destroy the token as well as recording the refusal. Marking
                # the proposal rejected stops *this* door - a later `approve`
                # sees it is no longer queued - but the token is a credential
                # in its own right, and `POST /tools/execute` will spend it
                # without ever looking at a run. Without this, "I approved
                # these three" leaves the other eleven executable for as long
                # as the confirmation lifetime allows, while the audit trail
                # says they were refused.
                self._tools.revoke(proposal.token)
                self._runs.resolve(
                    run.id, proposal.id, ProposalState.REJECTED, "not approved"
                )
                continue
            try:
                result = self._tools.execute(
                    proposal.tool,
                    proposal.arguments,
                    confirmation=proposal.token,
                )
            except ToolError as exc:
                # An expired or unknown token is the common case after a
                # restart, and is not a failure of the tool - see
                # `orchestrator/store.py`.
                state = (
                    ProposalState.EXPIRED
                    if "token" in str(exc).lower()
                    else ProposalState.FAILED
                )
                log.warning("run #%s: %s %s", run.id, proposal.tool, exc)
                # Terminal either way, so the token has no further use. Most of
                # these are already gone - an expired token, or one the manager
                # consumed before the tool itself failed - and `revoke` says so
                # by returning False. The case worth covering is a fingerprint
                # mismatch, which the manager deliberately does *not* consume so
                # that one wrong call cannot cancel a real confirmation. That
                # protection is about someone else's token, not this one, and
                # this proposal is finished with it.
                self._tools.revoke(proposal.token)
                self._runs.resolve(run.id, proposal.id, state, str(exc))
                continue
            self._runs.resolve(
                run.id,
                proposal.id,
                ProposalState.APPROVED,
                (result.output or "")[:500],
            )

        run = self._runs.resume(run.id)
        # Steps may remain if the run stopped on its budget rather than on the
        # end of the plan. Those steps now see the changes that just landed.
        if self._planner.get(run.plan_id).next_step is not None:
            return self.advance(run.id)
        return self._runs.finish(run.id, RunStatus.DONE, "complete")

    def cancel(self, run_id: int) -> Run:
        """Call the run off, and destroy what it was holding.

        `RunStore.cancel` marks the queued writes rejected, which is the record
        half of the trap its own docstring names. The tokens are the other
        half, and they are the part `ToolManager.execute` actually checks.

        Revoking first, then cancelling: a cancel that failed partway would
        otherwise leave a run still holding live tokens it had already been
        told to give up.
        """
        for proposal in self._runs.get(run_id).queued:
            self._tools.revoke(proposal.token)
        return self._runs.cancel(run_id)
