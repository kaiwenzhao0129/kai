"""Diary storage.

Shares the memory database file, for the reason `kai.planner.store` already
gives: Kai's state stays one file, so backing it up remains a single `cp`. The
tables are the diary's own; memory does not know they exist and does not read
them.

The file's `PRAGMA user_version` belongs to `kai.memory.store` and is not
touched here. That is the planner's precedent rather than an oversight - a
second writer bumping a version another module owns is how two modules end up
disagreeing about what a number means. `CREATE TABLE IF NOT EXISTS` is this
module's entire migration story.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from kai.diary.models import Entry
from kai.errors import DiaryError

SCHEMA = """
CREATE TABLE IF NOT EXISTS diary_entries (
    id               INTEGER PRIMARY KEY,
    entry_date       TEXT    NOT NULL UNIQUE,
    title            TEXT,
    body             TEXT    NOT NULL,
    mood             TEXT,
    model            TEXT    NOT NULL,
    personality_hash TEXT    NOT NULL,
    created_at       TEXT    NOT NULL
);

-- The page reads newest-first and nothing reads by id, so the index that
-- matters is the one on the date. UNIQUE above already provides it; this
-- exists only to make the ordering explicit to anyone reading the schema.
CREATE INDEX IF NOT EXISTS diary_entries_recent ON diary_entries (entry_date DESC);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Store:
    """Thin SQLite wrapper. Knows tables, not meaning."""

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
            columns = {
                row["name"]
                for row in self._connection.execute("PRAGMA table_info(diary_entries)")
            }
            if "personas" not in columns:
                self._connection.execute(
                    "ALTER TABLE diary_entries ADD COLUMN personas TEXT"
                )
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
            except sqlite3.Error as exc:
                self._connection.rollback()
                raise DiaryError(str(exc)) from exc

    def _query(self, sql: str, params: tuple = ()) -> builtins.list[sqlite3.Row]:
        with self._lock:
            try:
                return self._connection.execute(sql, params).fetchall()
            except sqlite3.Error as exc:
                raise DiaryError(str(exc)) from exc

    def put(
        self,
        entry_date: date,
        title: str | None,
        body: str,
        mood: str | None,
        model: str,
        personality_hash: str,
        personas: Sequence[str] = (),
    ) -> int:
        """Write the account of a day, replacing any existing one.

        Upsert rather than insert: a day has one account of itself, and a
        writer that ran twice - a manual rewrite, a backfill overlapping the
        scheduler - must not produce two. `created_at` is refreshed with the
        text because the row is a new piece of writing, not an edit of the
        old one.
        """
        with self._write() as connection:
            cursor = connection.execute(
                """
                INSERT INTO diary_entries
                    (entry_date, title, body, mood, model, personality_hash,
                     created_at, personas)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (entry_date) DO UPDATE SET
                    title            = excluded.title,
                    body             = excluded.body,
                    mood             = excluded.mood,
                    model            = excluded.model,
                    personality_hash = excluded.personality_hash,
                    created_at       = excluded.created_at,
                    personas         = excluded.personas
                RETURNING id
                """,
                (
                    entry_date.isoformat(),
                    title,
                    body,
                    mood,
                    model,
                    personality_hash,
                    _now(),
                    json.dumps(list(personas)) if personas else None,
                ),
            )
            return int(cursor.fetchone()["id"])

    def get(self, entry_date: date) -> Entry | None:
        rows = self._query(
            "SELECT * FROM diary_entries WHERE entry_date = ?",
            (entry_date.isoformat(),),
        )
        return _entry(rows[0]) if rows else None

    def recent(self, limit: int, before: date | None = None) -> list[Entry]:
        """Entries newest first, optionally starting before a date."""
        sql = "SELECT * FROM diary_entries"
        params: list = []
        if before is not None:
            sql += " WHERE entry_date < ?"
            params.append(before.isoformat())
        sql += " ORDER BY entry_date DESC LIMIT ?"
        params.append(limit)
        return [_entry(row) for row in self._query(sql, tuple(params))]

    def dates(self, first: date, last: date) -> set[date]:
        """Which days in a range already have an entry."""
        rows = self._query(
            "SELECT entry_date FROM diary_entries WHERE entry_date BETWEEN ? AND ?",
            (first.isoformat(), last.isoformat()),
        )
        return {date.fromisoformat(row["entry_date"]) for row in rows}

    def delete(self, entry_date: date) -> bool:
        with self._write() as connection:
            return (
                connection.execute(
                    "DELETE FROM diary_entries WHERE entry_date = ?",
                    (entry_date.isoformat(),),
                ).rowcount
                > 0
            )

    def count(self) -> int:
        return int(self._query("SELECT COUNT(*) AS n FROM diary_entries")[0]["n"])


def _entry(row: sqlite3.Row) -> Entry:
    return Entry(
        id=row["id"],
        entry_date=date.fromisoformat(row["entry_date"]),
        title=row["title"],
        body=row["body"],
        mood=row["mood"],
        model=row["model"],
        personality_hash=row["personality_hash"],
        created_at=datetime.fromisoformat(row["created_at"]),
        personas=tuple(json.loads(row["personas"])) if row["personas"] else (),
    )
