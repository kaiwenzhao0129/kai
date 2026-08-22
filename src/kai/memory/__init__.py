"""Memory - what Kai keeps, and what it deliberately does not.

**This module must not contain** AI reasoning or user interaction. It decides
*what* is worth keeping and *where* it goes; it never decides what a
conversation means. `summarize()` therefore takes a summariser function from the
caller rather than importing the brain - which is what keeps memory testable
without a model, and keeps the brain unaware that memory exists.

Two kinds of memory, because humans have two:

**Short-term** is the current conversation, stored verbatim as turns.
**Long-term** is distilled: facts, preferences, projects, decisions, summaries.

The goal is explicitly *not* to store every conversation. A system that
remembers everything is as unusable as one that remembers nothing - the useful
signal drowns. Long-term memories are written on purpose, deduplicated on
insert, and ranked by importance.

Specification: `specs/05-memory.md`
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path

from kai.config import Config, MemoryConfig
from kai.errors import MemoryNotFoundError
from kai.logging import get_logger
from kai.memory.models import Conversation, Kind, Record, Turn
from kai.memory.store import Store

__all__ = [
    "Memory",
    "Kind",
    "Record",
    "Turn",
    "Conversation",
    "Summariser",
    "NAME",
    "SPEC",
]

NAME = "memory"
SPEC = "specs/05-memory.md"

log = get_logger(__name__)

Summariser = Callable[[str], str]
"""Turns conversation text into a summary. Supplied by the caller - the backend
wires the brain in. Memory never imports it."""

MIN_CONTENT_LENGTH = 3
_FTS_TOKEN = re.compile(r"[\w']+")


def _fts_query(text: str) -> str:
    """Turn free text into a safe FTS5 query.

    User input goes straight into MATCH, and FTS5 has its own syntax: bare
    `AND`, `*`, `"` or `:` would either error or silently mean something else.
    Each word is extracted and quoted, then OR-ed, so a question like
    `what's my GPU?` searches for its words rather than exploding.
    """
    tokens = _FTS_TOKEN.findall(text)
    if not tokens:
        return '""'
    return " OR ".join(f'"{token}"' for token in tokens)


class Memory:
    """Kai's memory. Owns a single SQLite file."""

    def __init__(self, store: Store) -> None:
        self._store = store

    @classmethod
    def from_config(cls, config: Config | MemoryConfig) -> Memory:
        section = config.memory if isinstance(config, Config) else config
        log.info("memory at %s", section.path)
        return cls(Store(section.path))

    @classmethod
    def in_memory(cls) -> Memory:
        """An ephemeral instance, for tests and for trying things out."""
        return cls(Store(":memory:"))

    @property
    def path(self) -> Path:
        return self._store.path

    def close(self) -> None:
        self._store.close()

    # -- long-term --------------------------------------------------------

    def store(
        self,
        content: str,
        *,
        kind: Kind = Kind.FACT,
        subject: str | None = None,
        importance: int = 1,
        source: str | None = None,
    ) -> Record:
        """Remember something. Idempotent for identical content.

        Trivial content is rejected rather than stored: the cheapest way to keep
        memory useful is to not fill it with noise in the first place.
        """
        content = content.strip()
        if len(content) < MIN_CONTENT_LENGTH:
            raise ValueError(
                f"content is too short to be worth remembering: {content!r}"
            )
        importance = max(1, min(5, importance))

        memory_id = self._store.add_memory(kind, content, subject, importance, source)
        record = self._store.get_memory(memory_id)
        assert record is not None  # just written
        log.debug("stored %s #%s: %.60s", kind.value, memory_id, content)
        return record

    def search(
        self, query: str, *, kind: Kind | None = None, limit: int = 10
    ) -> list[Record]:
        """Find memories matching free text, best match first."""
        if not query.strip():
            return []
        return self._store.search_memories(_fts_query(query), kind, limit)

    def recall(self, *, kind: Kind | None = None, limit: int = 10) -> list[Record]:
        """The most important memories, no query needed.

        Used to seed a conversation - preferences and projects a model should
        know before being asked anything.
        """
        return self._store.recent_memories(kind, limit)

    def get(self, memory_id: int) -> Record:
        record = self._store.get_memory(memory_id)
        if record is None:
            raise MemoryNotFoundError(f"no memory with id {memory_id}")
        return record

    def forget(self, memory_id: int) -> None:
        """Delete a memory permanently.

        Not optional. Anything that remembers must be able to be told to stop.
        """
        if not self._store.delete_memory(memory_id):
            raise MemoryNotFoundError(f"no memory with id {memory_id}")
        log.info("forgot memory #%s", memory_id)

    def count(self) -> int:
        return self._store.count_memories()

    # -- short-term -------------------------------------------------------

    def start_conversation(self, title: str | None = None) -> Conversation:
        conversation_id = self._store.create_conversation(title)
        conversation = self._store.get_conversation(conversation_id)
        assert conversation is not None
        return conversation

    def add_turn(self, conversation_id: int, role: str, content: str) -> Turn:
        if self._store.get_conversation(conversation_id) is None:
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")
        turn_id = self._store.add_turn(conversation_id, role, content)
        return next(
            turn for turn in self._store.turns(conversation_id) if turn.id == turn_id
        )

    def history(self, conversation_id: int, *, limit: int | None = None) -> list[Turn]:
        """Turns in chronological order. `limit` keeps the most recent."""
        if self._store.get_conversation(conversation_id) is None:
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")
        return self._store.turns(conversation_id, limit)

    def conversation(self, conversation_id: int) -> Conversation:
        conversation = self._store.get_conversation(conversation_id)
        if conversation is None:
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")
        return conversation

    def delete_conversation(self, conversation_id: int) -> None:
        if not self._store.delete_conversation(conversation_id):
            raise MemoryNotFoundError(f"no conversation with id {conversation_id}")

    # -- distillation -----------------------------------------------------

    def summarize(
        self,
        conversation_id: int,
        summariser: Summariser,
        *,
        subject: str | None = None,
    ) -> Record:
        """Compress a conversation into one long-term memory.

        `summariser` is injected. Memory decides *what* to summarise and where
        the result goes; it never decides what the conversation meant. That is
        the boundary this module exists to hold - and it is why this can be
        tested with `lambda text: "..."` and no model.
        """
        turns = self.history(conversation_id)
        if not turns:
            raise ValueError(f"conversation {conversation_id} has no turns")

        transcript = "\n".join(f"{turn.role}: {turn.content}" for turn in turns)
        summary = summariser(transcript).strip()
        if not summary:
            raise ValueError("summariser returned nothing")

        return self.store(
            summary,
            kind=Kind.SUMMARY,
            subject=subject,
            importance=2,
            source=f"conversation:{conversation_id}",
        )

    def context_for(self, prompt: str, *, limit: int = 5) -> Sequence[Record]:
        """Memories worth putting in front of the model for this prompt.

        Search results first, then important memories that did not match, so a
        stated preference still applies to a question that never mentions it.
        """
        found = list(self.search(prompt, limit=limit))
        seen = {record.id for record in found}
        for record in self.recall(limit=limit):
            if len(found) >= limit:
                break
            if record.id not in seen:
                found.append(record)
        return found
