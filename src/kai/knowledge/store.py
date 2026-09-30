"""Entity and relation storage.

Shares the memory database, as every other store does. Two tables and a lot of
care about one thing: **a relation is unique on (subject, predicate, object)**.

That uniqueness is what stops the same fact accumulating every time a model
reads the same memory again. Without it, "Gaming PC runs LM Studio" would appear
forty times after a month of nightly extraction, and a graph that grows without
learning anything is worse than no graph.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kai.knowledge.models import Entity, Kind, Relation, Source, normalise

SCHEMA = """
CREATE TABLE IF NOT EXISTS entities (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    name       TEXT NOT NULL,
    key        TEXT NOT NULL,
    aliases    TEXT NOT NULL DEFAULT '[]',
    attributes TEXT NOT NULL DEFAULT '{}',
    note       TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT 'user',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (kind, key)
);
CREATE INDEX IF NOT EXISTS entities_key ON entities (key);

CREATE TABLE IF NOT EXISTS entity_aliases (
    alias     TEXT    NOT NULL,
    entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    PRIMARY KEY (alias, entity_id)
);

CREATE TABLE IF NOT EXISTS relations (
    id         INTEGER PRIMARY KEY,
    subject_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    predicate  TEXT    NOT NULL,
    object_id  INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    source     TEXT    NOT NULL DEFAULT 'user',
    detail     TEXT    NOT NULL DEFAULT '',
    memory_id  INTEGER,
    created_at TEXT    NOT NULL,
    UNIQUE (subject_id, predicate, object_id)
);
CREATE INDEX IF NOT EXISTS relations_subject ON relations (subject_id);
CREATE INDEX IF NOT EXISTS relations_object ON relations (object_id);
CREATE INDEX IF NOT EXISTS relations_source ON relations (source);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _inserted(cursor: sqlite3.Cursor) -> int:
    """The id of the row just inserted.

    `lastrowid` is `int | None`, and None means the insert did not happen -
    returning a made-up id from that would hand the caller a handle to a row
    that does not exist.
    """
    if cursor.lastrowid is None:  # pragma: no cover - sqlite always sets it
        raise sqlite3.IntegrityError("the insert reported no row id")
    return cursor.lastrowid


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(str(path), check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.executescript(SCHEMA)
            self._connection.commit()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._connection
                self._connection.commit()
            except Exception:
                self._connection.rollback()
                raise

    def _query(self, sql: str, params: tuple = ()) -> builtins.list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql, params).fetchall()

    # -- entities ---------------------------------------------------------

    def upsert_entity(
        self,
        *,
        kind: Kind,
        name: str,
        aliases: Sequence[str] = (),
        attributes: Mapping[str, Any] | None = None,
        note: str = "",
        source: Source = Source.USER,
    ) -> int:
        """Create, or merge into what is already there.

        Merging rather than replacing: learning a new alias for something must
        not discard the attributes it already had, and a model re-reading old
        memory should refine an entity rather than reset it.
        """
        key = normalise(name)
        existing = self.find_entity(kind, key)
        stamp = _now()

        if existing is None:
            with self._write() as connection:
                cursor = connection.execute(
                    "INSERT INTO entities (kind, name, key, aliases, attributes, "
                    " note, source, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        kind.value,
                        name,
                        key,
                        json.dumps(sorted({a for a in aliases if a})),
                        json.dumps(dict(attributes or {}), default=str),
                        note,
                        source.value,
                        stamp,
                        stamp,
                    ),
                )
                entity_id = _inserted(cursor)
            self._index_aliases(entity_id, key, aliases)
            return entity_id

        merged_aliases = sorted(set(existing.aliases) | {a for a in aliases if a})
        merged_attributes = {**existing.attributes, **dict(attributes or {})}
        with self._write() as connection:
            connection.execute(
                "UPDATE entities SET aliases = ?, attributes = ?, note = ?, "
                "updated_at = ? WHERE id = ?",
                (
                    json.dumps(merged_aliases),
                    json.dumps(merged_attributes, default=str),
                    note or existing.note,
                    stamp,
                    existing.id,
                ),
            )
        self._index_aliases(existing.id, key, merged_aliases)
        return existing.id

    def _index_aliases(self, entity_id: int, key: str, aliases: Sequence[str]) -> None:
        """Keep the lookup table in step. Normalised, so matching is tolerant."""
        with self._write() as connection:
            for alias in {key, *(normalise(a) for a in aliases if a)}:
                connection.execute(
                    "INSERT OR IGNORE INTO entity_aliases (alias, entity_id) "
                    "VALUES (?, ?)",
                    (alias, entity_id),
                )

    def get_entity(self, entity_id: int) -> Entity | None:
        rows = self._query("SELECT * FROM entities WHERE id = ?", (entity_id,))
        return self._to_entity(rows[0]) if rows else None

    def find_entity(self, kind: Kind, key: str) -> Entity | None:
        rows = self._query(
            "SELECT * FROM entities WHERE kind = ? AND key = ?", (kind.value, key)
        )
        return self._to_entity(rows[0]) if rows else None

    def resolve(self, text: str, kind: Kind | None = None) -> list[Entity]:
        """Every entity whose name or alias matches, tolerantly."""
        alias = normalise(text)
        if not alias:
            return []
        sql = (
            "SELECT e.* FROM entities e JOIN entity_aliases a ON a.entity_id = e.id "
            "WHERE a.alias = ?"
        )
        params: tuple = (alias,)
        if kind is not None:
            sql += " AND e.kind = ?"
            params += (kind.value,)
        return [self._to_entity(row) for row in self._query(sql, params)]

    def search_entities(self, fragment: str, limit: int = 20) -> list[Entity]:
        """Loose substring match, for a person browsing rather than a lookup."""
        pattern = f"%{normalise(fragment)}%"
        return [
            self._to_entity(row)
            for row in self._query(
                "SELECT DISTINCT e.* FROM entities e "
                "JOIN entity_aliases a ON a.entity_id = e.id "
                "WHERE a.alias LIKE ? ORDER BY e.name LIMIT ?",
                (pattern, limit),
            )
        ]

    def list_entities(self, kind: Kind | None = None, limit: int = 100) -> list[Entity]:
        if kind is None:
            rows = self._query("SELECT * FROM entities ORDER BY name LIMIT ?", (limit,))
        else:
            rows = self._query(
                "SELECT * FROM entities WHERE kind = ? ORDER BY name LIMIT ?",
                (kind.value, limit),
            )
        return [self._to_entity(row) for row in rows]

    def delete_entity(self, entity_id: int) -> bool:
        with self._write() as connection:
            cursor = connection.execute(
                "DELETE FROM entities WHERE id = ?", (entity_id,)
            )
        return cursor.rowcount > 0

    def count(self) -> tuple[int, int]:
        entities = self._query("SELECT COUNT(*) AS n FROM entities")[0]["n"]
        relations = self._query("SELECT COUNT(*) AS n FROM relations")[0]["n"]
        return int(entities), int(relations)

    # -- relations --------------------------------------------------------

    def relate(
        self,
        *,
        subject_id: int,
        predicate: str,
        object_id: int,
        source: Source,
        detail: str = "",
        memory_id: int | None = None,
    ) -> int:
        """Assert a relation. Idempotent on (subject, predicate, object)."""
        with self._write() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO relations (subject_id, predicate, object_id, "
                " source, detail, memory_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    subject_id,
                    normalise(predicate).replace(" ", "_"),
                    object_id,
                    source.value,
                    detail,
                    memory_id,
                    _now(),
                ),
            )
            row = connection.execute(
                "SELECT id FROM relations WHERE subject_id = ? AND predicate = ? "
                "AND object_id = ?",
                (subject_id, normalise(predicate).replace(" ", "_"), object_id),
            ).fetchone()
        return int(row["id"])

    def relations_for(self, entity_id: int) -> list[Relation]:
        """Everything touching this entity, in either direction."""
        return [
            self._to_relation(row)
            for row in self._query(
                "SELECT r.*, s.name AS subject_name, o.name AS object_name "
                "FROM relations r "
                "JOIN entities s ON s.id = r.subject_id "
                "JOIN entities o ON o.id = r.object_id "
                "WHERE r.subject_id = ? OR r.object_id = ? ORDER BY r.id",
                (entity_id, entity_id),
            )
        ]

    def conflicting(self, subject_id: int, predicate: str) -> list[Relation]:
        """Existing relations with the same subject and predicate.

        Used to notice that something already `runs` a different thing. Reported
        rather than resolved: being wrong loudly beats being wrong quietly, and
        a machine can genuinely run two models.
        """
        return [
            self._to_relation(row)
            for row in self._query(
                "SELECT r.*, s.name AS subject_name, o.name AS object_name "
                "FROM relations r "
                "JOIN entities s ON s.id = r.subject_id "
                "JOIN entities o ON o.id = r.object_id "
                "WHERE r.subject_id = ? AND r.predicate = ?",
                (subject_id, normalise(predicate).replace(" ", "_")),
            )
        ]

    def delete_relation(self, relation_id: int) -> bool:
        with self._write() as connection:
            cursor = connection.execute(
                "DELETE FROM relations WHERE id = ?", (relation_id,)
            )
        return cursor.rowcount > 0

    def forget_memory(self, memory_id: int) -> int:
        """Remove every relation extracted from one memory, and any entity the
        extraction made up that is now about nothing. Returns relations gone."""
        with self._write() as connection:
            ends = connection.execute(
                "SELECT subject_id, object_id FROM relations WHERE memory_id = ?",
                (memory_id,),
            ).fetchall()
            removed = connection.execute(
                "DELETE FROM relations WHERE memory_id = ?", (memory_id,)
            ).rowcount
            for entity_id in {e for row in ends for e in row}:
                connection.execute(
                    """
                    DELETE FROM entities
                    WHERE id = ? AND source = ? AND note = '' AND attributes = '{}'
                      AND NOT EXISTS (
                        SELECT 1 FROM relations
                        WHERE subject_id = ? OR object_id = ?
                      )
                    """,
                    (entity_id, Source.MODEL.value, entity_id, entity_id),
                )
        return removed

    def forget_source(self, source: Source) -> int:
        """Remove every relation from one source. How a bad extraction run is
        undone without touching what a person stated."""
        with self._write() as connection:
            cursor = connection.execute(
                "DELETE FROM relations WHERE source = ?", (source.value,)
            )
        return cursor.rowcount

    # -- rows to objects --------------------------------------------------

    @staticmethod
    def _to_entity(row: sqlite3.Row) -> Entity:
        return Entity(
            id=int(row["id"]),
            kind=Kind(row["kind"]),
            name=row["name"],
            key=row["key"],
            aliases=tuple(json.loads(row["aliases"])),
            attributes=json.loads(row["attributes"]),
            note=row["note"],
            source=Source(row["source"]),
            created_at=_parse(row["created_at"]),
            updated_at=_parse(row["updated_at"]),
        )

    @staticmethod
    def _to_relation(row: sqlite3.Row) -> Relation:
        return Relation(
            id=int(row["id"]),
            subject_id=int(row["subject_id"]),
            predicate=row["predicate"],
            object_id=int(row["object_id"]),
            source=Source(row["source"]),
            detail=row["detail"],
            memory_id=row["memory_id"],
            created_at=_parse(row["created_at"]),
            subject=row["subject_name"],
            object=row["object_name"],
        )
