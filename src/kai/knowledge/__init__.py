"""Knowledge - what Kai knows, and how the things it knows relate.

**This module must not contain** language-model logic, memory, or text storage.
It owns entities and the edges between them. Learning from prose needs a model,
so an `Extractor` arrives as a callable the caller supplies - the same shape
memory uses for its summariser and the diary for its writer.

## Memory is not knowledge

| | memory | knowledge |
|---|---|---|
| holds | what was said | what is true |
| shape | text, ranked | nouns and edges |
| answers | "what did I say about X" | "what is X, and what is it part of" |
| duplicates | deduplicated on insert | impossible: an edge is unique |

Ask memory about the gaming PC and you get sentences that mention it. Ask this
and you get the machine, what is in it, what that runs, and what that serves.

## Provenance is not optional

Every relation records its `source`. A graph asserting *Gaming PC runs LM Studio*
with no attribution cannot be corrected, cannot be audited, and cannot answer
"how do you know that" - which makes it a pile of confident guesses with a
diagram.

It matters most for `Source.MODEL`. The useful way to populate this is to have a
model read memory and propose facts, and a model proposing facts is exactly the
thing that has to be attributable and reversible. `forget(Source.MODEL)` undoes
an entire bad extraction run without touching a word a person stated.

## No inference

Kai does not conclude that because A contains B and B runs C, A runs C.
Transitive reasoning over a graph a model populated is a confident-nonsense
generator, and every wrong edge would breed more of them.

Specification: `specs/15-knowledge.md`
"""

from __future__ import annotations

import builtins
import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from kai.config import Config, MemoryConfig
from kai.errors import EntityNotFoundError
from kai.knowledge.models import (
    Entity,
    Kind,
    Neighbourhood,
    Relation,
    Source,
    normalise,
)
from kai.knowledge.store import Store
from kai.logging import get_logger

__all__ = [
    "Knowledge",
    "Entity",
    "Relation",
    "Kind",
    "Source",
    "Neighbourhood",
    "Extractor",
    "normalise",
    "NAME",
    "SPEC",
]

NAME = "knowledge"
SPEC = "specs/15-knowledge.md"

log = get_logger(__name__)

Extractor = Callable[[str], str]
"""Turns prose into proposed facts as JSON. Supplied by the caller; this module
never learns that a model exists."""

MAX_DEPTH = 3
"""How far `around` will walk.

Three hops from a person reaches most of what is worth putting in a prompt. Much
further and a neighbourhood becomes the whole graph, which is not context - it
is the same problem as dumping all of memory, one abstraction up.
"""

EXTRACT_PROMPT = """Read the text and list the factual relationships in it.

Reply with JSON only, as a list of objects with these keys:
  subject, subject_kind, predicate, object, object_kind

Kinds must be one of: person, place, project, machine, organisation, document,
concept.
Predicates are short verb phrases: contains, runs, serves, works_at, lives_in,
part_of, owns, uses.

Record only what the text states. Do not infer, do not add general knowledge,
and return [] if there are no clear relationships.

Text:
"""


class Knowledge:
    """The graph. Owns entities and edges; knows nothing about models."""

    def __init__(self, store: Store) -> None:
        self._store = store

    @classmethod
    def from_config(cls, config: Config | MemoryConfig) -> Knowledge:
        section = config.memory if isinstance(config, Config) else config
        return cls(Store(section.path))

    @classmethod
    def in_memory(cls) -> Knowledge:
        return cls(Store(":memory:"))

    def close(self) -> None:
        self._store.close()

    # -- entities ---------------------------------------------------------

    def add(
        self,
        name: str,
        kind: Kind = Kind.CONCEPT,
        *,
        aliases: Sequence[str] = (),
        attributes: Mapping[str, Any] | None = None,
        note: str = "",
        source: Source = Source.USER,
    ) -> Entity:
        """Add an entity, or merge into the one that is already there."""
        if not name.strip():
            raise ValueError("an entity needs a name")
        entity_id = self._store.upsert_entity(
            kind=kind,
            name=name.strip(),
            aliases=aliases,
            attributes=attributes,
            note=note,
            source=source,
        )
        return self.get(entity_id)

    def get(self, entity_id: int) -> Entity:
        entity = self._store.get_entity(entity_id)
        if entity is None:
            raise EntityNotFoundError(f"no entity with id {entity_id}")
        return entity

    def resolve(self, text: str, kind: Kind | None = None) -> builtins.list[Entity]:
        """Everything that could be meant by this name."""
        return self._store.resolve(text, kind)

    def one(self, text: str, kind: Kind | None = None) -> Entity | None:
        """The single entity meant by this name, or `None` if it is ambiguous.

        Ambiguity returns nothing rather than guessing. Picking the first of two
        `Venus` entities would attach a fact to the wrong thing, and a wrong
        edge in a graph is worse than a missing one - it will be read back as
        true and reasoned from.
        """
        found = self._store.resolve(text, kind)
        return found[0] if len(found) == 1 else None

    def search(self, fragment: str, limit: int = 20) -> builtins.list[Entity]:
        return self._store.search_entities(fragment, limit)

    def list(
        self, *, kind: Kind | None = None, limit: int = 100
    ) -> builtins.list[Entity]:
        return self._store.list_entities(kind, limit)

    def forget_entity(self, entity_id: int) -> bool:
        """Remove an entity and every edge touching it."""
        return self._store.delete_entity(entity_id)

    @property
    def size(self) -> tuple[int, int]:
        """How many entities and relations. For a status page."""
        return self._store.count()

    # -- relations --------------------------------------------------------

    def relate(
        self,
        subject: str | int,
        predicate: str,
        obj: str | int,
        *,
        source: Source = Source.USER,
        detail: str = "",
        memory_id: int | None = None,
        subject_kind: Kind = Kind.CONCEPT,
        object_kind: Kind = Kind.CONCEPT,
    ) -> Relation:
        """Connect two things, creating either if it is named and unknown."""
        if not predicate.strip():
            raise ValueError("a relation needs a predicate")
        subject_id = self._entity_id(subject, subject_kind, source)
        object_id = self._entity_id(obj, object_kind, source)
        if subject_id == object_id:
            raise ValueError("an entity cannot be related to itself")

        relation_id = self._store.relate(
            subject_id=subject_id,
            predicate=predicate,
            object_id=object_id,
            source=source,
            detail=detail,
            memory_id=memory_id,
        )
        return next(
            r for r in self._store.relations_for(subject_id) if r.id == relation_id
        )

    def conflicts(self, subject: str | int, predicate: str) -> builtins.list[Relation]:
        """What is already asserted for this subject and predicate.

        Surfaced rather than resolved. A machine can genuinely run two models,
        so an automatic overwrite would destroy a true fact to make room for
        another true fact.
        """
        entity = (
            self.get(subject) if isinstance(subject, int) else self.one(str(subject))
        )
        return self._store.conflicting(entity.id, predicate) if entity else []

    def relations(self, entity_id: int) -> builtins.list[Relation]:
        return self._store.relations_for(entity_id)

    def forget_relation(self, relation_id: int) -> bool:
        return self._store.delete_relation(relation_id)

    def forget_memory(self, memory_id: int) -> int:
        """What was read out of one memory, for when that memory is forgotten.

        Without this a deleted memory lived on as an edge: the owner forgot
        "moving to UCSD" (#56) and Kai still said "you're moving to UCSD next
        month" that night, from `user -moving_to-> UCSD`, extracted from #56.
        What a person stated, or a model entity that still means something
        else, stays.
        """
        removed = self._store.forget_memory(memory_id)
        if removed:
            log.info("forgot %d relation(s) from memory #%s", removed, memory_id)
        return removed

    def forget(self, source: Source) -> int:
        """Undo everything one source claimed. Returns how many edges went."""
        removed = self._store.forget_source(source)
        log.info("forgot %d relation(s) from %s", removed, source.value)
        return removed

    # -- walking ----------------------------------------------------------

    def around(self, entity_id: int, depth: int = 1) -> Neighbourhood:
        """The entity, and what reaches it within `depth` hops."""
        depth = max(1, min(depth, MAX_DEPTH))
        root = self.get(entity_id)

        seen = {root.id: root}
        edges: dict[int, Relation] = {}
        frontier = [root.id]

        for _ in range(depth):
            following = []
            for current in frontier:
                for relation in self._store.relations_for(current):
                    edges[relation.id] = relation
                    for other in (relation.subject_id, relation.object_id):
                        if other not in seen:
                            found = self._store.get_entity(other)
                            if found is not None:
                                seen[other] = found
                                following.append(other)
            frontier = following
            if not frontier:
                break

        return Neighbourhood(
            root=root,
            entities=tuple(seen.values()),
            relations=tuple(edges.values()),
            depth=depth,
        )

    def pinned(self, names: Sequence[str], *, depth: int = 1) -> str:
        """The named entities, rendered as `context_for` would, whether or not
        anything mentions them - what Kai should always know (the owner).

        A name that resolves to nothing, or to two things, is skipped: a
        pinned block that guessed would be a wrong fact on every turn.
        """
        blocks = []
        for name in names:
            entity = self.one(name)
            if entity is None:
                continue
            # The entity's own note and attributes first: `render` lists only
            # what it is linked to, and a profile of the owner is mostly note.
            lines = [f"{entity.name} ({entity.kind}): {entity.note}".rstrip(": ")]
            lines += [f"- {key}: {value}" for key, value in entity.attributes.items()]
            linked = self.around(entity.id, depth).render()
            if linked and not linked.endswith("nothing linked yet"):
                lines.append(linked)
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    def context_for(self, text: str, *, depth: int = 1, limit: int = 3) -> str:
        """What Kai knows about the things named in this text.

        Rendered rather than returned as objects, because the consumer is a
        prompt. Empty when nothing is recognised, so a caller can add it without
        checking.

        Only unambiguous mentions are used - `one` returns nothing for a name
        that could mean two things, and guessing which would put a wrong fact in
        front of the model.
        """
        words = normalise(text).split()
        candidates: list[Entity] = []
        # Longest phrases first, so "gaming pc" wins over "pc".
        for span in (3, 2, 1):
            for start in range(len(words) - span + 1):
                phrase = " ".join(words[start : start + span])
                found = self.one(phrase)
                if found is not None and found not in candidates:
                    candidates.append(found)

        blocks = [
            self.around(entity.id, depth).render() for entity in candidates[:limit]
        ]
        return "\n\n".join(block for block in blocks if block)

    # -- learning ---------------------------------------------------------

    def learn(
        self,
        text: str,
        extractor: Extractor,
        *,
        memory_id: int | None = None,
    ) -> builtins.list[Relation]:
        """Read prose and record the relationships in it.

        The model proposes; this module decides what a relation is, normalises
        the predicate, and stamps `MODEL` on every edge so the whole run can be
        undone later. A proposal that does not parse is dropped rather than
        guessed at.
        """
        if not text.strip():
            return []

        raw = extractor(EXTRACT_PROMPT + text)
        proposals = _parse_proposals(raw)
        if not proposals:
            log.info("extraction produced nothing usable")
            return []

        learned = []
        for proposal in proposals:
            try:
                learned.append(
                    self.relate(
                        proposal["subject"],
                        proposal["predicate"],
                        proposal["object"],
                        source=Source.MODEL,
                        detail=f"extracted from memory #{memory_id}"
                        if memory_id
                        else "extracted from text",
                        memory_id=memory_id,
                        subject_kind=proposal["subject_kind"],
                        object_kind=proposal["object_kind"],
                    )
                )
            except (ValueError, KeyError) as exc:
                log.info("dropped a proposed relation: %s", exc)
        log.info(
            "learned %d relation(s) from %d proposal(s)", len(learned), len(proposals)
        )
        return learned

    # -- internals --------------------------------------------------------

    def _entity_id(self, value: str | int, kind: Kind, source: Source) -> int:
        if isinstance(value, int):
            return self.get(value).id
        found = self.one(str(value))
        if found is not None:
            return found.id
        return self.add(str(value), kind, source=source).id


def _parse_proposals(raw: str) -> list[dict]:
    """Pull the relation list out of whatever the model replied with.

    Tolerant of a fenced code block and of prose either side, because a model
    told to reply with JSON only will still sometimes explain itself first.
    Nothing here is trusted: a proposal missing a field is dropped, and an
    unknown kind becomes `concept` rather than an error - the alternative is
    losing a good fact over a bad label.
    """
    text = raw.strip()
    if "```" in text:
        parts = text.split("```")
        text = max(parts, key=len).removeprefix("json").strip()
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1:
        return []

    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []

    kinds = {k.value for k in Kind}
    proposals = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        subject = str(item.get("subject", "")).strip()
        predicate = str(item.get("predicate", "")).strip()
        obj = str(item.get("object", "")).strip()
        if not (subject and predicate and obj):
            continue
        proposals.append(
            {
                "subject": subject,
                "predicate": predicate,
                "object": obj,
                "subject_kind": Kind(
                    str(item.get("subject_kind", "")).lower()
                    if str(item.get("subject_kind", "")).lower() in kinds
                    else Kind.CONCEPT
                ),
                "object_kind": Kind(
                    str(item.get("object_kind", "")).lower()
                    if str(item.get("object_kind", "")).lower() in kinds
                    else Kind.CONCEPT
                ),
            }
        )
    return proposals
