"""Entities, the relations between them, and where each came from."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class Kind(StrEnum):
    """What sort of thing an entity is.

    A small closed set on purpose. It exists to make "show me every machine"
    answerable, not to classify the world - anything finer belongs in
    `attributes`, which is free-form for exactly that reason.
    """

    PERSON = "person"
    PLACE = "place"
    PROJECT = "project"
    MACHINE = "machine"
    ORGANISATION = "organisation"
    DOCUMENT = "document"
    """A pointer to something memory or the filesystem holds. Not its contents -
    chunking and indexing text is memory's job and it already does it."""

    CONCEPT = "concept"
    """The honest catch-all. Better than inventing a kind per noun."""


class Source(StrEnum):
    """Who claims this is true. The difference between a fact and a guess."""

    USER = "user"
    """Stated directly. Trusted, and only a person changes it."""

    MODEL = "model"
    """Proposed by a model reading memory. Attributable, and removable in one
    go - which is the whole reason this is a separate value."""

    SYSTEM = "system"
    """Observed by Kai itself: a node that answered, a run that finished."""


def normalise(text: str) -> str:
    """The comparable form of a name or a predicate.

    Lowercase, punctuation to spaces, collapsed. So `RX 9070 XT`, `rx-9070-xt`
    and `RX  9070  XT` are one thing, and `Gaming PC` is found by asking for
    `gaming pc`.

    Deliberately crude. A tolerant match that occasionally merges two things is
    recoverable by a person; a strict one that hides what you asked for looks
    like Kai simply not knowing.
    """
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


@dataclass(frozen=True, slots=True)
class Entity:
    """A thing Kai knows about."""

    id: int
    kind: Kind
    name: str
    """As a person would write it. `key` is what lookups compare."""

    key: str
    aliases: tuple[str, ...] = ()
    attributes: dict[str, Any] = field(default_factory=dict)
    """Free-form. Where 'vram: 16GB' lives, because inventing a column per
    property of every kind of thing is how a schema becomes a museum."""

    note: str = ""
    source: Source = Source.USER
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def matches(self, text: str) -> bool:
        wanted = normalise(text)
        return wanted == self.key or wanted in {normalise(a) for a in self.aliases}


@dataclass(frozen=True, slots=True)
class Relation:
    """A directed, attributed claim that two entities are connected."""

    id: int
    subject_id: int
    predicate: str
    object_id: int
    source: Source
    detail: str = ""
    """Where it came from in words - "stated 2026-08-27", "memory #41"."""

    memory_id: int | None = None
    """The memory record this was read out of, when there was one. The link
    back to the sentence, so knowledge never has to store the sentence."""

    created_at: datetime | None = None

    subject: str = ""
    object: str = ""
    """Names, filled in when a relation is read back. Convenience for rendering;
    the ids are the truth."""

    def describe(self) -> str:
        return f"{self.subject} {self.predicate} {self.object}"


@dataclass(frozen=True, slots=True)
class Neighbourhood:
    """An entity and what reaches it, out to some depth."""

    root: Entity
    entities: tuple[Entity, ...]
    relations: tuple[Relation, ...]
    depth: int

    def render(self) -> str:
        """A form a model can read.

        Lines rather than a diagram: the consumer is a prompt, and a prompt is
        text. `docs/knowledge.md` shows what this looks like.
        """
        if not self.relations:
            return f"{self.root.name} ({self.root.kind.value}) - nothing linked yet"

        header = f"{self.root.name} ({self.root.kind.value})"
        if self.root.note:
            header += f": {self.root.note}"
        lines = [header]
        for relation in self.relations:
            lines.append(f"- {relation.describe()}")
        return "\n".join(lines)
