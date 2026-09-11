"""What Kai remembers, and in what shapes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Kind(StrEnum):
    """Memory types are separate because they are recalled differently.

    A preference should surface almost always; a decision matters when its
    subject comes up; a summary is a compressed conversation. Storing them in
    one undifferentiated pile is what makes assistants either forgetful or
    overwhelming.
    """

    FACT = "fact"
    """Something true about the world or the user. "Runs Ubuntu 26.04."""

    PREFERENCE = "preference"
    """How the user wants Kai to behave. "Prefers concise answers."""

    PROJECT = "project"
    """Ongoing work. "Building Kai, a local-first assistant."""

    DECISION = "decision"
    """A choice made, so it is not relitigated. "Chose Qwen over Llama."""

    SUMMARY = "summary"
    """A compressed conversation, written by the brain via summarize()."""


@dataclass(frozen=True, slots=True)
class Record:
    """One long-term memory."""

    id: int
    kind: Kind
    content: str
    subject: str | None
    importance: int
    source: str | None
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None = None
    """When a person agreed this may act, or `None` if Kai inferred it and
    nobody has.

    Only preferences are gated on it, and the asymmetry is the point: a fact is
    a recollection, surfaced when the question touches it, and being wrong
    about one costs an odd answer. A preference shapes *every* reply, so one
    inferred from a passing remark quietly redefines how Kai behaves - which is
    the thing `specs/phase-4.md` forbids outright."""

    @property
    def confirmed(self) -> bool:
        return self.confirmed_at is not None


@dataclass(frozen=True, slots=True)
class Turn:
    """One message in a conversation. Short-term memory."""

    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Conversation:
    id: int
    title: str | None
    started_at: datetime
    turn_count: int = 0
