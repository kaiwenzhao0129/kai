"""SQLite storage.

One file, chosen deliberately. Everything Kai remembers lives in
`{data_dir}/memory.db`, so backing it up is `cp memory.db elsewhere` and
inspecting it is `sqlite3 memory.db`. Since backups are declined for this
deployment, the recovery story being trivial matters more, not less.

Search uses FTS5, which ships with SQLite. That keeps Kai's most useful feature
dependency-free; embeddings can come later without changing the interface.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from kai.errors import MemoryError as KaiMemoryError
from kai.logging import get_logger
from kai.memory.models import Conversation, Kind, Record, Turn

log = get_logger(__name__)

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id         INTEGER PRIMARY KEY,
    kind       TEXT    NOT NULL,
    content    TEXT    NOT NULL,
    subject    TEXT,
    importance INTEGER NOT NULL DEFAULT 1,
    source     TEXT,
    created_at TEXT    NOT NULL,
    updated_at TEXT    NOT NULL
);

-- Storing the same thing twice is the main way a memory system becomes noise.
CREATE UNIQUE INDEX IF NOT EXISTS memories_unique
    ON memories (kind, content);
CREATE INDEX IF NOT EXISTS memories_kind ON memories (kind, importance DESC);

-- External-content FTS: the index references memories rather than copying it,
-- so the text is stored once.
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content, subject, content='memories', content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content, subject)
    VALUES (new.id, new.content, new.subject);
END;
CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, subject)
    VALUES ('delete', old.id, old.content, old.subject);
END;
CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, subject)
    VALUES ('delete', old.id, old.content, old.subject);
    INSERT INTO memories_fts(rowid, content, subject)
    VALUES (new.id, new.content, new.subject);
END;

CREATE TABLE IF NOT EXISTS conversations (
    id         INTEGER PRIMARY KEY,
    title      TEXT,
    started_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS turns (
    id              INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT    NOT NULL,
    content         TEXT    NOT NULL,
    created_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS turns_conversation ON turns (conversation_id, id);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


class Store:
    """Thin SQLite wrapper. Knows tables, not meaning."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)

        # check_same_thread=False because the backend serves requests from a
        # thread pool. Every write goes through _lock, so access is serialised
        # by us rather than by sqlite refusing.
        self._connection = sqlite3.connect(str(path), check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()

        with self._lock:
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.executescript(SCHEMA)
            self._connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._connection.commit()

        if str(path) != ":memory:":
            # Memory is personal by definition; do not leave it group-readable.
            try:
                self.path.chmod(0o600)
            except OSError:  # pragma: no cover - unusual filesystems
                log.warning("could not restrict permissions on %s", self.path)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._connection
                self._connection.commit()
            except sqlite3.Error as exc:
                self._connection.rollback()
                raise KaiMemoryError(str(exc)) from exc

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            try:
                return self._connection.execute(sql, params).fetchall()
            except sqlite3.Error as exc:
                raise KaiMemoryError(str(exc)) from exc

    # -- long-term --------------------------------------------------------

    def add_memory(
        self,
        kind: Kind,
        content: str,
        subject: str | None,
        importance: int,
        source: str | None,
    ) -> int:
        """Insert, or bump an existing identical memory. Returns its id."""
        now = _now()
        with self._write() as connection:
            cursor = connection.execute(
                """
                INSERT INTO memories
                    (kind, content, subject, importance, source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (kind, content) DO UPDATE SET
                    importance = MAX(memories.importance, excluded.importance),
                    subject    = COALESCE(excluded.subject, memories.subject),
                    updated_at = excluded.updated_at
                RETURNING id
                """,
                (kind.value, content, subject, importance, source, now, now),
            )
            return int(cursor.fetchone()["id"])

    def get_memory(self, memory_id: int) -> Record | None:
        rows = self._query("SELECT * FROM memories WHERE id = ?", (memory_id,))
        return _record(rows[0]) if rows else None

    def delete_memory(self, memory_id: int) -> bool:
        with self._write() as connection:
            return (
                connection.execute(
                    "DELETE FROM memories WHERE id = ?", (memory_id,)
                ).rowcount
                > 0
            )

    def search_memories(
        self, query: str, kind: Kind | None, limit: int
    ) -> list[Record]:
        sql = """
            SELECT m.* FROM memories_fts f
            JOIN memories m ON m.id = f.rowid
            WHERE memories_fts MATCH ?
        """
        params: list = [query]
        if kind is not None:
            sql += " AND m.kind = ?"
            params.append(kind.value)
        sql += " ORDER BY bm25(memories_fts), m.importance DESC LIMIT ?"
        params.append(limit)
        return [_record(row) for row in self._query(sql, tuple(params))]

    def recent_memories(self, kind: Kind | None, limit: int) -> list[Record]:
        sql = "SELECT * FROM memories"
        params: list = []
        if kind is not None:
            sql += " WHERE kind = ?"
            params.append(kind.value)
        sql += " ORDER BY importance DESC, updated_at DESC LIMIT ?"
        params.append(limit)
        return [_record(row) for row in self._query(sql, tuple(params))]

    def count_memories(self) -> int:
        return int(self._query("SELECT COUNT(*) AS n FROM memories")[0]["n"])

    # -- short-term -------------------------------------------------------

    def create_conversation(self, title: str | None) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO conversations (title, started_at)"
                " VALUES (?, ?) RETURNING id",
                (title, _now()),
            )
            return int(cursor.fetchone()["id"])

    def get_conversation(self, conversation_id: int) -> Conversation | None:
        rows = self._query(
            """
            SELECT c.*, (SELECT COUNT(*) FROM turns t WHERE t.conversation_id = c.id)
                   AS turn_count
            FROM conversations c WHERE c.id = ?
            """,
            (conversation_id,),
        )
        if not rows:
            return None
        row = rows[0]
        return Conversation(
            id=row["id"],
            title=row["title"],
            started_at=_parse(row["started_at"]),
            turn_count=row["turn_count"],
        )

    def add_turn(self, conversation_id: int, role: str, content: str) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                """
                INSERT INTO turns (conversation_id, role, content, created_at)
                VALUES (?, ?, ?, ?) RETURNING id
                """,
                (conversation_id, role, content, _now()),
            )
            return int(cursor.fetchone()["id"])

    def turns(self, conversation_id: int, limit: int | None = None) -> list[Turn]:
        sql = "SELECT * FROM turns WHERE conversation_id = ? ORDER BY id"
        params: list = [conversation_id]
        if limit is not None:
            # Take the newest N, then restore chronological order - a model
            # given a conversation backwards produces nonsense.
            sql = (
                "SELECT * FROM (SELECT * FROM turns WHERE conversation_id = ?"
                " ORDER BY id DESC LIMIT ?) ORDER BY id"
            )
            params.append(limit)
        return [
            Turn(
                id=row["id"],
                conversation_id=row["conversation_id"],
                role=row["role"],
                content=row["content"],
                created_at=_parse(row["created_at"]),
            )
            for row in self._query(sql, tuple(params))
        ]

    def delete_conversation(self, conversation_id: int) -> bool:
        with self._write() as connection:
            return (
                connection.execute(
                    "DELETE FROM conversations WHERE id = ?", (conversation_id,)
                ).rowcount
                > 0
            )


def _record(row: sqlite3.Row) -> Record:
    return Record(
        id=row["id"],
        kind=Kind(row["kind"]),
        content=row["content"],
        subject=row["subject"],
        importance=row["importance"],
        source=row["source"],
        created_at=_parse(row["created_at"]),
        updated_at=_parse(row["updated_at"]),
    )
