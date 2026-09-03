"""Delivery records.

Shares the memory database, as every other store does, and is append-only in
the same sense the audit log is: a row is inserted before a send is attempted
and settled once, and nothing ever deletes one.

Recording first is not bookkeeping. The failure this module exists to prevent
is a silence nobody can account for, and a store written only on success turns
"Kai never told me" and "Kai tried and the network was down" into the same
empty table.
"""

from __future__ import annotations

import builtins
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from kai.outbound.models import RESOLVED_SUFFIX, Delivery, State

SCHEMA = """
CREATE TABLE IF NOT EXISTS deliveries (
    id         INTEGER PRIMARY KEY,
    key        TEXT    NOT NULL,
    channel    TEXT    NOT NULL DEFAULT '',
    title      TEXT    NOT NULL,
    body       TEXT    NOT NULL DEFAULT '',
    state      TEXT    NOT NULL DEFAULT 'pending',
    detail     TEXT    NOT NULL DEFAULT '',
    created_at TEXT    NOT NULL,
    settled_at TEXT
);
CREATE INDEX IF NOT EXISTS deliveries_at ON deliveries (created_at DESC);
CREATE INDEX IF NOT EXISTS deliveries_key ON deliveries (key, created_at DESC);
CREATE INDEX IF NOT EXISTS deliveries_state ON deliveries (state, created_at DESC);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value).astimezone() if value else None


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

    # -- writing ----------------------------------------------------------

    def open(self, *, key: str, channel: str, title: str, body: str) -> int:
        """Write down an intention to send. Returns the row to settle."""
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO deliveries (key, channel, title, body, state, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (key, channel, title, body, State.PENDING.value, _now()),
            )
        return int(cursor.lastrowid or 0)

    def settle(self, delivery_id: int, state: State, detail: str = "") -> None:
        """Say what happened. Called once per row, and only from `pending`."""
        with self._write() as connection:
            connection.execute(
                "UPDATE deliveries SET state = ?, detail = ?, settled_at = ?"
                " WHERE id = ? AND state = ?",
                (state.value, detail[:500], _now(), delivery_id, State.PENDING.value),
            )

    # -- reading ----------------------------------------------------------

    def get(self, delivery_id: int) -> Delivery | None:
        rows = self._query("SELECT * FROM deliveries WHERE id = ?", (delivery_id,))
        return self._to_delivery(rows[0]) if rows else None

    def list(
        self,
        *,
        state: State | None = None,
        key: str | None = None,
        limit: int = 100,
    ) -> builtins.list[Delivery]:
        clauses: builtins.list[str] = []
        params: builtins.list[object] = []
        if state is not None:
            clauses.append("state = ?")
            params.append(state.value)
        if key is not None:
            clauses.append("key = ?")
            params.append(key)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._query(
            f"SELECT * FROM deliveries {where} ORDER BY id DESC LIMIT ?", tuple(params)
        )
        return [self._to_delivery(row) for row in rows]

    def last_sent(self, key: str) -> Delivery | None:
        """The most recent delivery of this key that actually reached somebody.

        Deliberately `sent` only. Deduplicating against suppressions would let
        each suppression push the window forward and silence the notification
        for as long as it kept repeating - which is precisely the case where it
        most needs to get through again.
        """
        rows = self._query(
            "SELECT * FROM deliveries WHERE key = ? AND state = ?"
            " ORDER BY id DESC LIMIT 1",
            (key, State.SENT.value),
        )
        return self._to_delivery(rows[0]) if rows else None

    def last_sent_with_prefix(self, prefix: str) -> Delivery | None:
        """The most recent delivered notification whose key starts with `prefix`.

        Used to answer "what is currently outstanding" for a family of related
        notifications. The self-check keys on which checks are failing, so the
        key changes as the failure does - `self-check:brain-answers` becomes
        `self-check:brain-answers,memory-recall` - and a resolution has to find
        whichever one was last actually sent rather than guess at the wording.

        Resolutions themselves are excluded. They share the family prefix by
        construction (`<key>:resolved`), and a resolution that counted as
        something outstanding would be a thing that needed resolving.
        """
        rows = self._query(
            "SELECT * FROM deliveries WHERE key LIKE ? AND key NOT LIKE ?"
            " AND state = ? ORDER BY id DESC LIMIT 1",
            (f"{prefix}%", f"%{RESOLVED_SUFFIX}", State.SENT.value),
        )
        return self._to_delivery(rows[0]) if rows else None

    def sent_since(self, moment: datetime) -> int:
        """How many notifications got out lately. The rate limit's numerator."""
        rows = self._query(
            "SELECT COUNT(*) AS n FROM deliveries WHERE state = ? AND created_at >= ?",
            (State.SENT.value, moment.astimezone(UTC).isoformat()),
        )
        return int(rows[0]["n"])

    def count(self) -> int:
        return int(self._query("SELECT COUNT(*) AS n FROM deliveries")[0]["n"])

    def _query(self, sql: str, params: tuple = ()) -> builtins.list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql, params).fetchall()

    @staticmethod
    def _to_delivery(row: sqlite3.Row) -> Delivery:
        created = _parse(row["created_at"])
        assert created is not None
        return Delivery(
            id=int(row["id"]),
            key=row["key"],
            channel=row["channel"],
            title=row["title"],
            body=row["body"],
            state=State(row["state"]),
            detail=row["detail"],
            created_at=created,
            settled_at=_parse(row["settled_at"]),
        )
