"""Plans and steps."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class PlanStatus(StrEnum):
    ACTIVE = "active"
    DONE = "done"
    ABANDONED = "abandoned"
    """Kept rather than deleted. Knowing a goal was dropped is information."""


class StepStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


@dataclass(frozen=True, slots=True)
class Step:
    id: int
    plan_id: int
    position: int
    description: str
    status: StepStatus
    notes: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class Plan:
    id: int
    goal: str
    status: PlanStatus
    created_at: datetime
    updated_at: datetime
    steps: tuple[Step, ...] = field(default_factory=tuple)

    conversation_id: int | None = None
    """Which conversation this came from, when it came from one.

    `None` for a plan made through `POST /plans`, by a scheduled task, or before
    Module 26 existed. Those belong to nobody and are shown to everybody, which
    is the honest reading of work Kai is in the middle of and cannot attribute.
    """

    @property
    def next_step(self) -> Step | None:
        """The first step still to do. What "where was I?" actually means."""
        return next(
            (step for step in self.steps if step.status is StepStatus.PENDING),
            None,
        )

    @property
    def progress(self) -> tuple[int, int]:
        finished = sum(
            1
            for step in self.steps
            if step.status in (StepStatus.DONE, StepStatus.SKIPPED)
        )
        return finished, len(self.steps)
