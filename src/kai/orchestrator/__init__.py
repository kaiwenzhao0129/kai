"""Orchestrator - the loop that turns a goal into work that actually happened.

**This module must not contain** language-model logic, tool execution, or
planning. It owns what a *run* is: which plan it is working through, what each
step produced, which writes it is holding, and which of those transitions are
legal. The reasoning and the acting are supplied by the backend
(`kai/backend/orchestrator.py`), exactly as memory takes a summariser and the
diary takes its material.

## What this owns that the planner and the agent loop do not

| | planner | agent loop | run |
|---|---|---|---|
| knows the goal | yes | no | yes |
| knows what was *done* | no | for one turn | for every step |
| survives a restart | yes | no | yes |
| can be cancelled | — | no | yes |
| holds writes for review | no | within a turn | across the whole run |

A plan is the intention and does not change when work happens. A run is the
attempt: two runs at the same plan are two different histories, and the plan
does not become wrong because one of them failed.

## Why writes are held rather than executed

A model may name a tool and never approve one (`specs/06-tools.md`). The
orchestrator does not soften that - it only changes how often a person is
interrupted by it. Writes accumulate as proposals, each carrying the
confirmation token `ToolManager` issued for those exact arguments, and the run
stops. A human sees the whole batch and decides. Approving is still the manager
consuming a token it minted; there is no second path.

Specification: `specs/13-orchestrator.md`
"""

from __future__ import annotations

import builtins
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from kai.config import Config, MemoryConfig
from kai.errors import RunFinishedError, RunNotFoundError
from kai.logging import get_logger
from kai.orchestrator.models import (
    TERMINAL,
    Proposal,
    ProposalState,
    Run,
    RunStatus,
    StepRecord,
)
from kai.orchestrator.store import Store

__all__ = [
    "Runs",
    "Run",
    "RunStatus",
    "StepRecord",
    "Proposal",
    "ProposalState",
    "TERMINAL",
    "NAME",
    "SPEC",
]

NAME = "orchestrator"
SPEC = "specs/13-orchestrator.md"

log = get_logger(__name__)

MAX_STEPS_PER_RUN = 20
"""How many steps one run may execute before it stops on its own.

The planner already caps a plan at 20 steps, so this is not usually the binding
limit. It exists because a run can gain steps while it is running, and an
orchestrator that will keep going for as long as work keeps appearing is a
runaway rather than an assistant.
"""


class Runs:
    """Owns runs and the transitions between their states."""

    def __init__(self, store: Store) -> None:
        self._store = store

    @classmethod
    def from_config(cls, config: Config | MemoryConfig) -> Runs:
        section = config.memory if isinstance(config, Config) else config
        return cls(Store(section.path))

    @classmethod
    def in_memory(cls) -> Runs:
        return cls(Store(":memory:"))

    def close(self) -> None:
        self._store.close()

    # -- reading ----------------------------------------------------------

    def get(self, run_id: int) -> Run:
        run = self._store.get_run(run_id)
        if run is None:
            raise RunNotFoundError(f"no run with id {run_id}")
        return run

    def list(
        self, *, status: RunStatus | None = None, limit: int = 20
    ) -> builtins.list[Run]:
        return self._store.list_runs(status, limit)

    # -- lifecycle --------------------------------------------------------

    def start(self, goal: str, plan_id: int, trace: str = "") -> Run:
        """Open a run against a plan that already exists."""
        run_id = self._store.create_run(goal.strip(), plan_id, trace)
        log.info("run #%s started for plan #%s", run_id, plan_id)
        return self.get(run_id)

    def record_step(
        self,
        run_id: int,
        *,
        position: int,
        description: str,
        answer: str,
        tools_used: Sequence[str] = (),
        stopped: str | None = None,
    ) -> Run:
        """Write down what one step produced. Does not change the run's status."""
        run = self._require_open(run_id)
        self._store.add_step(run.id, position, description, answer, tools_used, stopped)
        return self.get(run.id)

    def queue(self, run_id: int, proposals: Iterable[Mapping[str, Any]]) -> Run:
        """Hold writes for review and stop the run.

        Each mapping is one write, carrying the manager's token. Queueing
        nothing is not an error - a step that turned out to need no changes is
        an ordinary outcome - but it does not stop the run either.
        """
        run = self._require_open(run_id)
        count = 0
        for proposal in proposals:
            self._store.add_proposal(
                run.id,
                tool=proposal["tool"],
                arguments=proposal.get("arguments", {}),
                permission=proposal["permission"],
                summary=proposal["summary"],
                token=proposal["token"],
                target=proposal.get("target"),
            )
            count += 1

        if count:
            self._store.set_run_status(
                run.id, RunStatus.AWAITING_APPROVAL, "approval_required"
            )
            log.info("run #%s holding %d write(s) for approval", run.id, count)

        reloaded = self.get(run.id)
        for group in reloaded.conflicts:
            # Loud, because the person about to approve these is the only one
            # who can tell whether the model changing its mind was intentional.
            log.warning(
                "run #%s: %d writes to %s - approving all of them runs all of "
                "them, and the last wins",
                reloaded.id,
                len(group),
                group[0].target,
            )
        return reloaded

    def resolve(
        self,
        run_id: int,
        proposal_id: int,
        state: ProposalState,
        detail: str | None = None,
    ) -> Run:
        """Record what happened to one held write."""
        if state is ProposalState.QUEUED:
            raise ValueError("resolve moves a proposal out of 'queued', not into it")
        run = self.get(run_id)
        if not self._store.set_proposal_state(proposal_id, state, detail):
            raise RunNotFoundError(f"no proposal with id {proposal_id}")
        return self.get(run.id)

    def resume(self, run_id: int) -> Run:
        """Put an approved run back to work.

        Refuses while anything is still queued: a run that carried on with
        undecided writes would be quietly dropping them.
        """
        run = self.get(run_id)
        if run.finished:
            raise RunFinishedError(f"run #{run_id} is {run.status.value}")
        if run.queued:
            raise RunFinishedError(
                f"run #{run_id} still has {len(run.queued)} write(s) awaiting a "
                "decision"
            )
        self._store.set_run_status(run.id, RunStatus.RUNNING, None)
        return self.get(run.id)

    def finish(self, run_id: int, status: RunStatus, stopped: str | None = None) -> Run:
        if status not in TERMINAL:
            raise ValueError(f"{status.value!r} is not a terminal status")
        run = self.get(run_id)
        self._store.set_run_status(run.id, status, stopped)
        log.info("run #%s finished: %s (%s)", run.id, status.value, stopped or "-")
        return self.get(run.id)

    def cancel(self, run_id: int) -> Run:
        """Call a run off.

        Queued writes are rejected rather than left dangling - a cancelled run
        holding approvable actions is a trap, because approving one later would
        act on a decision the person already reversed.
        """
        run = self.get(run_id)
        if run.finished:
            return run
        for proposal in run.queued:
            self._store.set_proposal_state(
                proposal.id, ProposalState.REJECTED, "run cancelled"
            )
        return self.finish(run.id, RunStatus.CANCELLED, "cancelled")

    # -- internals --------------------------------------------------------

    def _require_open(self, run_id: int) -> Run:
        run = self.get(run_id)
        if run.finished:
            raise RunFinishedError(
                f"run #{run_id} is {run.status.value} and does not advance again"
            )
        return run
