"""Event storage.

Shares the memory database, as every other store does. Append-only, like the
audit log and for the same reason: "what did Kai see" must be answerable later,
including when the answer is "and it did nothing about it".

The unique index on `key` is the idempotency guarantee. A producer that
reconnects and re-reads its backlog inserts the same rows again; the second
insert is a no-op and the caller is told which it was.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kai.events.models import Event, Source

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY,
    key         TEXT    NOT NULL UNIQUE,
    producer    TEXT    NOT NULL,
    kind        TEXT    NOT NULL,
    origin      TEXT    NOT NULL DEFAULT '',
    body        TEXT    NOT NULL DEFAULT '',
    at          TEXT    NOT NULL,
    received_at TEXT    NOT NULL,
    raw         TEXT    NOT NULL DEFAULT '{}',
    fired       TEXT    NOT NULL DEFAULT '[]',
    source      TEXT    NOT NULL DEFAULT 'external'
);
CREATE INDEX IF NOT EXISTS events_at ON events (at DESC);
CREATE INDEX IF NOT EXISTS events_kind ON events (kind, at DESC);
CREATE INDEX IF NOT EXISTS events_producer ON events (producer, at DESC);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone()


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(str(path), check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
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

    def record(
        self,
        *,
        key: str,
        producer: str,
        kind: str,
        body: str,
        at: datetime,
        origin: str = "",
        raw: Mapping[str, Any] | None = None,
    ) -> tuple[int, bool]:
        """Store an event. Returns its id and whether it was new.

        The caller needs to know which, because a replay must be accepted
        without being acted on a second time.
        """
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO events "
                "(key, producer, kind, origin, body, at, received_at, raw, source) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    producer,
                    kind,
                    origin,
                    body,
                    at.astimezone(UTC).isoformat(),
                    _now(),
                    json.dumps(dict(raw or {}), default=str),
                    Source.EXTERNAL.value,
                ),
            )
            fresh = cursor.rowcount > 0
            row = connection.execute(
                "SELECT id FROM events WHERE key = ?", (key,)
            ).fetchone()
        return int(row["id"]), fresh

    def set_fired(self, event_id: int, names: builtins.list[str]) -> None:
        """Record which tasks an event woke. The only field ever updated, and
        only once, immediately after firing."""
        with self._write() as connection:
            connection.execute(
                "UPDATE events SET fired = ? WHERE id = ?",
                (json.dumps(names), event_id),
            )

    def get(self, event_id: int) -> Event | None:
        rows = self._query("SELECT * FROM events WHERE id = ?", (event_id,))
        return self._to_event(rows[0]) if rows else None

    def list(
        self,
        *,
        producer: str | None = None,
        kind: str | None = None,
        limit: int = 100,
    ) -> builtins.list[Event]:
        clauses: builtins.list[str] = []
        params: builtins.list[object] = []
        if producer is not None:
            clauses.append("producer = ?")
            params.append(producer)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._query(
            f"SELECT * FROM events {where} ORDER BY at DESC, id DESC LIMIT ?",
            tuple(params),
        )
        return [self._to_event(row) for row in rows]

    def since(self, moment: datetime, limit: int = 20) -> builtins.list[Event]:
        """Events the producer stamped after `moment`, newest first.

        Ordered by the producer's timestamp rather than arrival, which is what
        makes a delivered backlog read in the order it happened.
        """
        rows = self._query(
            "SELECT * FROM events WHERE at >= ? ORDER BY at DESC, id DESC LIMIT ?",
            (moment.astimezone(UTC).isoformat(), limit),
        )
        return [self._to_event(row) for row in rows]

    def count(self) -> int:
        return int(self._query("SELECT COUNT(*) AS n FROM events")[0]["n"])

    def _query(self, sql: str, params: tuple = ()) -> builtins.list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql, params).fetchall()

    @staticmethod
    def _to_event(row: sqlite3.Row) -> Event:
        return Event(
            id=int(row["id"]),
            key=row["key"],
            producer=row["producer"],
            kind=row["kind"],
            origin=row["origin"],
            body=row["body"],
            at=_parse(row["at"]),
            received_at=_parse(row["received_at"]),
            raw=json.loads(row["raw"]),
            fired=tuple(json.loads(row["fired"])),
            source=Source(row["source"]),
        )
