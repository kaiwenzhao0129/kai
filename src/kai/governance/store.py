"""The audit log and the stop switch, on disk.

Shares the memory database for the reason `planner/store.py` gives: Kai's state
stays one file. Two tables, with opposite shapes on purpose.

`audit_log` is **append-only**. There is no update and no delete, not because
SQLite would stop anyone but because nothing in Kai has a reason to reach for
one, and a log that some code path can rewrite is a story rather than a record.

`stop_switch` is a single row that is written and rewritten, because it
describes the present tense. It is persisted rather than held in memory for one
reason: **a stop undone by a crash is not a stop.** If somebody halts Kai and
the process dies, it must come back halted.
"""

from __future__ import annotations

import builtins
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from kai.governance.models import Event, Outcome, Stop
from kai.logging import get_logger
from kai.observability import trace

log = get_logger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY,
    at          TEXT    NOT NULL,
    tool        TEXT    NOT NULL,
    permission  TEXT    NOT NULL,
    outcome     TEXT    NOT NULL,
    ok          INTEGER,
    reason      TEXT,
    duration_ms REAL,
    arguments   TEXT    NOT NULL DEFAULT '',
    trace       TEXT
);
CREATE INDEX IF NOT EXISTS audit_log_at ON audit_log (at DESC);
CREATE INDEX IF NOT EXISTS audit_log_tool ON audit_log (tool, at DESC);
CREATE INDEX IF NOT EXISTS audit_log_trace ON audit_log (trace, id);

CREATE TABLE IF NOT EXISTS stop_switch (
    id     INTEGER PRIMARY KEY CHECK (id = 1),
    active INTEGER NOT NULL DEFAULT 0,
    reason TEXT,
    at     TEXT,
    by     TEXT
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _required(value: str | None, column: str) -> datetime:
    """Parse a column the schema declares NOT NULL.

    Separate from `_parse` because the two describe different columns. A NULL
    here means the row is corrupt, and building an object around it hides that
    until something much further away trips over it.
    """
    parsed = _parse(value)
    if parsed is None:
        raise sqlite3.IntegrityError(f"{column} is NULL but declared NOT NULL")
    return parsed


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
            self._connection.execute("PRAGMA journal_mode = WAL")
            # Migrate first. SCHEMA now indexes `trace`, and on a database
            # written by an older Kai that column does not exist yet - running
            # the script first fails with "no such column" and takes the whole
            # backend down on upgrade.
            self._migrate()
            self._connection.executescript(SCHEMA)
            self._connection.commit()

    def _migrate(self) -> None:
        """Add columns a database created by an older Kai will not have.

        `CREATE TABLE IF NOT EXISTS` does nothing to a table that already
        exists, so a schema edit is invisible to every deployment that has run
        before. Additive only, never a rewrite: this table is append-only, and
        a migration that rewrote rows would be the exact thing that rule
        forbids.
        """
        present = self._connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            ("audit_log",),
        ).fetchone()
        if present is None:
            return  # A fresh database. SCHEMA is about to create it correctly.

        columns = {
            row["name"]
            for row in self._connection.execute("PRAGMA table_info(audit_log)")
        }
        if "trace" not in columns:
            log.info("adding audit_log.trace to an existing database")
            self._connection.execute("ALTER TABLE audit_log ADD COLUMN trace TEXT")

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

    # -- audit ------------------------------------------------------------

    def append(
        self,
        *,
        tool: str,
        permission: str,
        outcome: Outcome,
        ok: bool | None = None,
        reason: str | None = None,
        duration_ms: float | None = None,
        arguments: str = "",
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO audit_log "
                "(at, tool, permission, outcome, ok, reason, duration_ms, arguments, "
                " trace) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _now(),
                    tool,
                    permission,
                    outcome.value,
                    None if ok is None else int(ok),
                    reason,
                    duration_ms,
                    arguments,
                    trace.current(),
                ),
            )
        return _inserted(cursor)

    def events(
        self,
        *,
        tool: str | None = None,
        outcome: Outcome | None = None,
        trace_id: str | None = None,
        limit: int = 100,
    ) -> list[Event]:
        """Most recent first, because that is the question people ask."""
        clauses: builtins.list[str] = []
        params: builtins.list[object] = []
        if tool is not None:
            clauses.append("tool = ?")
            params.append(tool)
        if trace_id is not None:
            clauses.append("trace = ?")
            params.append(trace_id)
        if outcome is not None:
            clauses.append("outcome = ?")
            params.append(outcome.value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._connection.execute(
                f"SELECT * FROM audit_log {where} ORDER BY id DESC LIMIT ?",
                tuple(params),
            ).fetchall()
        return [
            Event(
                id=int(row["id"]),
                at=_required(row["at"], "at"),
                tool=row["tool"],
                permission=row["permission"],
                outcome=Outcome(row["outcome"]),
                ok=None if row["ok"] is None else bool(row["ok"]),
                reason=row["reason"],
                duration_ms=row["duration_ms"],
                arguments=row["arguments"],
                trace=row["trace"],
            )
            for row in rows
        ]

    def count_since(self, since: datetime, tool: str | None = None) -> int:
        """How many attempts were logged in a window. The rate limiter's input.

        Counts every attempt, including refusals: a caller hammering a limit is
        still generating load, and resetting its own budget by being refused
        would make the limit unenforceable.
        """
        stamp = since.isoformat()
        with self._lock:
            if tool is None:
                row = self._connection.execute(
                    "SELECT COUNT(*) AS n FROM audit_log WHERE at >= ?", (stamp,)
                ).fetchone()
            else:
                row = self._connection.execute(
                    "SELECT COUNT(*) AS n FROM audit_log WHERE at >= ? AND tool = ?",
                    (stamp, tool),
                ).fetchone()
        return int(row["n"])

    # -- stop switch ------------------------------------------------------

    def stop_state(self) -> Stop:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM stop_switch WHERE id = 1"
            ).fetchone()
        if row is None or not row["active"]:
            return Stop(active=False)
        return Stop(
            active=True,
            reason=row["reason"],
            # Nullable by design: cleared when the stop is released.
            at=_parse(row["at"]),
            by=row["by"],
        )

    def set_stop(self, active: bool, reason: str | None, by: str | None) -> Stop:
        with self._write() as connection:
            connection.execute(
                "INSERT INTO stop_switch (id, active, reason, at, by) "
                "VALUES (1, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "active = excluded.active, reason = excluded.reason, "
                "at = excluded.at, by = excluded.by",
                (int(active), reason, _now() if active else None, by),
            )
        return self.stop_state()
