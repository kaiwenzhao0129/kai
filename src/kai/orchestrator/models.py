"""Runs, the steps they executed, and the writes they are holding."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class RunStatus(StrEnum):
    RUNNING = "running"
    """Working through the plan. Nothing is waiting on a person."""

    AWAITING_APPROVAL = "awaiting_approval"
    """Stopped with writes queued. Only a human moves it from here."""

    DONE = "done"

    BLOCKED = "blocked"
    """It stopped and cannot continue by itself. `stopped` says why."""

    CANCELLED = "cancelled"
    """A person called it off. Kept, because a dropped goal is information -
    the same reason `PlanStatus.ABANDONED` exists."""


TERMINAL: frozenset[RunStatus] = frozenset(
    {RunStatus.DONE, RunStatus.BLOCKED, RunStatus.CANCELLED}
)
"""Statuses from which a run does not advance again."""


class ProposalState(StrEnum):
    QUEUED = "queued"
    """Recorded, shown to nobody yet, and not run."""

    APPROVED = "approved"
    """A human said yes and the tool ran."""

    REJECTED = "rejected"
    """A human said no. Kept, so a run reads back as what was decided rather
    than only what happened."""

    EXPIRED = "expired"
    """The confirmation token is no longer valid. Approval is impossible now,
    and pretending otherwise would be a lie about what a click would do."""

    FAILED = "failed"
    """Approved, ran, and the tool raised."""


@dataclass(frozen=True, slots=True)
class Proposal:
    """A write a run wants to make, waiting on a person.

    `token` is a handle on the manager's own confirmation, not a right to act.
    It is stored so a batch can be approved in one go, and it is worthless
    without the manager that issued it - which is the point.
    """

    id: int
    run_id: int
    tool: str
    arguments: dict[str, Any]
    permission: str
    summary: str
    token: str
    state: ProposalState
    detail: str | None
    """Why it failed, or what it returned. `None` while it is still queued."""

    created_at: datetime
    target: str | None = None
    """What this would change, when the tool declares which argument names it.

    Two queued writes to one path are two versions of one change. Without this
    a batch shows them as two unrelated actions, and a person approving both
    gets the second silently overwriting the first.
    """


@dataclass(frozen=True, slots=True)
class StepRecord:
    """What happened when the run worked on one step of its plan."""

    id: int
    run_id: int
    position: int
    description: str
    answer: str
    """What the model concluded for this step, in its own words."""

    tools_used: tuple[str, ...]
    stopped: str | None
    """Why the reasoning loop ended early on this step, if it did."""

    created_at: datetime


@dataclass(frozen=True, slots=True)
class Run:
    """One attempt at one goal, from plan to report."""

    id: int
    goal: str
    plan_id: int
    status: RunStatus
    stopped: str | None
    created_at: datetime
    updated_at: datetime
    steps: tuple[StepRecord, ...] = field(default_factory=tuple)
    proposals: tuple[Proposal, ...] = field(default_factory=tuple)
    trace: str = ""
    """Ties every generation and tool call made for this run together.

    Its own value rather than `run:{id}`, because the plan is drafted before the
    run exists and that generation is the one that answers *why*. A key derived
    from the id could not cover it; a key minted first can.
    """

    @property
    def queued(self) -> tuple[Proposal, ...]:
        """The writes still waiting on a decision."""
        return tuple(p for p in self.proposals if p.state is ProposalState.QUEUED)

    @property
    def conflicts(self) -> tuple[tuple[Proposal, ...], ...]:
        """Groups of queued writes aimed at the same thing, oldest first.

        Surfaced rather than resolved. Collapsing them automatically would mean
        approving something that was never listed, and two calls to one target
        are not always equivalent to the last of them - that is true for
        `write_file` and cannot be assumed for a tool this module has never
        seen.

        What it buys is that a person reviewing a batch is told *these three
        write to the same file, and the last one wins* instead of working it
        out from three paths that happen to match.
        """
        groups: dict[tuple[str, str], list[Proposal]] = {}
        for proposal in self.queued:
            if proposal.target is None:
                continue
            groups.setdefault((proposal.tool, proposal.target), []).append(proposal)
        return tuple(tuple(group) for group in groups.values() if len(group) > 1)

    @property
    def finished(self) -> bool:
        return self.status in TERMINAL
