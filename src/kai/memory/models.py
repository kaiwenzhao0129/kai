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

    evidence: int = 1
    """How many *distinct* sources this memory has been arrived at from.

    One means it was observed once, which is every memory at the moment it is
    written. It climbs when something Kai already remembers is arrived at again
    from somewhere else - a different conversation, a different tool call - and
    it does **not** climb when the same conversation is distilled twice, which
    is the whole reason it counts sources rather than occasions.

    This is the "repeated evidence" rung of `specs/phase-4.md` §4. There is no
    separate confidence score: a monotone function of this integer would be a
    second number saying the same thing, and the threshold is easier to argue
    with when it is a count of conversations."""

    persona_id: str | None = None
    """Whose preference this is. `None` - every memory before 2026-09-28, and
    every fact, decision and project - is shared: it is about the user, true
    whoever is speaking. A persona id means one character's own arrangement with
    the user ("Rin calls them Master"), recalled only while that persona is
    active. See `Scope`."""

    @property
    def confirmed(self) -> bool:
        return self.confirmed_at is not None


@dataclass(frozen=True, slots=True)
class Scope:
    """Whose memories a reader may see: the shared ones, plus `persona_id`'s.

    `Scope(None)` is Kai herself, and sees shared memories only - a nickname
    Rin was given must not turn up in Kai's mouth. Readers that pass no scope
    at all (the API, the diary, the checks) see everything, which is what a
    person inspecting memory needs.
    """

    persona_id: str | None = None

    def sees(self, record: Record) -> bool:
        return record.persona_id is None or record.persona_id == self.persona_id


@dataclass(frozen=True, slots=True)
class Turn:
    """One message in a conversation. Short-term memory."""

    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime
    persona_id: str | None = None
    """Which persona package was active. None is Kai herself - including every
    turn written before personas existed, which is why None and not "kai"."""
    device_id: str | None = None
    """Optional user-selected browser label, not verified hardware identity."""


@dataclass(frozen=True, slots=True)
class Conversation:
    id: int
    title: str | None
    started_at: datetime
    turn_count: int = 0
