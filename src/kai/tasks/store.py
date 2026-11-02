"""Task storage.

Shares the memory database, as every other store does. Schedules are stored as
columns rather than as a JSON blob: "which tasks run daily" and "what is due in
the next hour" are the two questions anybody actually asks, and both are a WHERE
clause against columns and a table scan and a JSON parse against a blob.

`task_attempts` is append-only, like the audit log and for the same reason. The
`tasks` row is mutable because it describes the present tense - a schedule is a
setting, and settings change.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

from kai.tasks.models import (
    Attempt,
    Outcome,
    Retry,
    Schedule,
    Task,
    TaskState,
    Trigger,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id             INTEGER PRIMARY KEY,
    name           TEXT    NOT NULL UNIQUE,
    action         TEXT    NOT NULL,
    arguments      TEXT    NOT NULL DEFAULT '{}',
    trigger        TEXT    NOT NULL,
    at             TEXT,
    every_seconds  REAL,
    daily_at       TEXT,
    event          TEXT,
    state          TEXT    NOT NULL DEFAULT 'active',
    retry_attempts INTEGER NOT NULL DEFAULT 3,
    retry_backoff  REAL    NOT NULL DEFAULT 30.0,
    created_at     TEXT    NOT NULL,
    next_due       TEXT,
    last_run       TEXT,
    last_outcome   TEXT
);
CREATE INDEX IF NOT EXISTS tasks_due ON tasks (state, next_due);
CREATE INDEX IF NOT EXISTS tasks_event ON tasks (event, state);

CREATE TABLE IF NOT EXISTS task_attempts (
    id          INTEGER PRIMARY KEY,
    task_id     INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    at          TEXT    NOT NULL,
    attempt     INTEGER NOT NULL DEFAULT 1,
    outcome     TEXT    NOT NULL,
    detail      TEXT    NOT NULL DEFAULT '',
    duration_ms REAL,
    trace       TEXT
);
CREATE INDEX IF NOT EXISTS task_attempts_task ON task_attempts (task_id, id DESC);

-- Follow-ups share the task clock and this database. They are never inferred.
CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY,
    topic TEXT NOT NULL,
    reason TEXT NOT NULL,
    opener TEXT NOT NULL,
    source TEXT NOT NULL,
    due_at TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'scheduled',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    offered_at TEXT,
    conversation_id INTEGER,
    accepted_choice TEXT
);
CREATE INDEX IF NOT EXISTS followups_state_due ON followups(state, due_at);
CREATE TABLE IF NOT EXISTS followup_settings (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    enabled INTEGER NOT NULL DEFAULT 0,
    quiet_start TEXT NOT NULL DEFAULT '22:00',
    quiet_end TEXT NOT NULL DEFAULT '08:00',
    min_hours REAL NOT NULL DEFAULT 12,
    activity TEXT NOT NULL DEFAULT 'available',
    initiative TEXT NOT NULL DEFAULT 'visual'
);
INSERT OR IGNORE INTO followup_settings(id) VALUES (1);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat() if value else None


def _parse(value: str | None) -> datetime | None:
    """Back into local time, because every schedule question is a local one."""
    return datetime.fromisoformat(value).astimezone() if value else None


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


def _time_of_day(value: str | None) -> time | None:
    """Parse `HH:MM`. `None` passes through; anything else is a fault.

    Splatting a generator into `time()` hid the arity: three colon-separated
    parts would have been an unrelated TypeError about `tzinfo`, a long way
    from the malformed string that caused it.
    """
    if not value:
        return None
    parts = value.split(":")
    if len(parts) != 2:
        raise ValueError(f"a time of day must be HH:MM, got {value!r}")
    hour, minute = (int(part) for part in parts)
    return time(hour, minute)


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
            columns = {
                row["name"]
                for row in self._connection.execute(
                    "PRAGMA table_info(followup_settings)"
                )
            }
            if "initiative" not in columns:
                self._connection.execute(
                    "ALTER TABLE followup_settings ADD COLUMN initiative TEXT "
                    "NOT NULL DEFAULT 'visual'"
                )
            followup_columns = {
                row["name"]
                for row in self._connection.execute("PRAGMA table_info(followups)")
            }
            if "accepted_choice" not in followup_columns:
                self._connection.execute(
                    "ALTER TABLE followups ADD COLUMN accepted_choice TEXT"
                )
            self._connection.commit()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    # Follow-ups reuse this store and the existing task scheduler.
    def followup_create(
        self, topic: str, reason: str, opener: str, source: str, due_at: datetime
    ) -> dict:
        with self._write() as connection:
            existing = connection.execute(
                "SELECT * FROM followups WHERE topic=? AND due_at=? AND "
                "state IN ('scheduled','ready','offered') ORDER BY id LIMIT 1",
                (topic, _iso(due_at)),
            ).fetchone()
            if existing:
                return dict(existing)
            cursor = connection.execute(
                "INSERT INTO followups("
                "topic,reason,opener,source,due_at,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (topic, reason, opener, source, _iso(due_at), _now(), _now()),
            )
            return self.followup_get(_inserted(cursor))

    def followup_get(self, followup_id: int) -> dict:
        rows = self._query("SELECT * FROM followups WHERE id = ?", (followup_id,))
        if not rows:
            raise KeyError(followup_id)
        return dict(rows[0])

    def followup_list(self) -> list[dict]:
        return [
            dict(row)
            for row in self._query(
                "SELECT * FROM followups ORDER BY created_at DESC, id DESC"
            )
        ]

    def followup_settings(self) -> dict:
        return dict(self._query("SELECT * FROM followup_settings WHERE id = 1")[0])

    def followup_configure(
        self,
        *,
        enabled: bool,
        quiet_start: str,
        quiet_end: str,
        min_hours: float,
        activity: str,
        initiative: str = "visual",
    ) -> dict:
        with self._write() as connection:
            connection.execute(
                "UPDATE followup_settings SET enabled=?, quiet_start=?, quiet_end=?, "
                "min_hours=?, activity=?, initiative=? WHERE id=1",
                (int(enabled), quiet_start, quiet_end, min_hours, activity, initiative),
            )
        return self.followup_settings()

    def followup_due(self, followup_id: int) -> dict:
        with self._write() as connection:
            connection.execute(
                "UPDATE followups SET state='ready', updated_at=? "
                "WHERE id=? AND state='scheduled'",
                (_now(), followup_id),
            )
        return self.followup_get(followup_id)

    def followup_claim(self, now: datetime) -> dict | None:
        """Claim one eligible prompt atomically; refresh never creates another."""
        with self._write() as connection:
            cursor = connection.execute(
                "UPDATE followups SET state='offered', offered_at=?, updated_at=? "
                "WHERE id=(SELECT id FROM followups WHERE state='ready' AND due_at<=? "
                "ORDER BY due_at,id LIMIT 1) AND NOT EXISTS "
                "(SELECT 1 FROM followups WHERE state='offered') RETURNING *",
                (_iso(now), _iso(now), _iso(now)),
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    def followup_last_offer(self) -> datetime | None:
        row = self._query("SELECT MAX(offered_at) AS at FROM followups")[0]
        return datetime.fromisoformat(row["at"]) if row["at"] else None

    def followup_next_ready(self) -> dict | None:
        rows = self._query(
            "SELECT * FROM followups WHERE state='ready' ORDER BY due_at,id LIMIT 1"
        )
        return dict(rows[0]) if rows else None

    def followup_transition(
        self,
        followup_id: int,
        before: str,
        after: str,
        *,
        due_at: datetime | None = None,
        conversation_id: int | None = None,
        accepted_choice: str | None = None,
    ) -> bool:
        with self._write() as connection:
            cursor = connection.execute(
                "UPDATE followups SET state=?, due_at=COALESCE(?,due_at), "
                "conversation_id=COALESCE(?,conversation_id), "
                "accepted_choice=COALESCE(?,accepted_choice), updated_at=? "
                "WHERE id=? AND state=?",
                (
                    after,
                    _iso(due_at),
                    conversation_id,
                    accepted_choice,
                    _now(),
                    followup_id,
                    before,
                ),
            )
            return cursor.rowcount > 0

    def followup_delete(self, followup_id: int) -> bool:
        with self._write() as connection:
            return (
                connection.execute(
                    "DELETE FROM followups WHERE id=?", (followup_id,)
                ).rowcount
                > 0
            )

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._connection
                self._connection.commit()
            except Exception:
                self._connection.rollback()
                raise

    # -- tasks ------------------------------------------------------------

    def create(
        self,
        *,
        name: str,
        action: str,
        arguments: Mapping[str, Any],
        schedule: Schedule,
        retry: Retry,
        next_due: datetime | None,
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO tasks (name, action, arguments, trigger, at, "
                " every_seconds, daily_at, event, retry_attempts, retry_backoff, "
                " created_at, next_due) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    name,
                    action,
                    json.dumps(dict(arguments), default=str),
                    schedule.trigger.value,
                    _iso(schedule.at),
                    schedule.every.total_seconds() if schedule.every else None,
                    schedule.daily_at.strftime("%H:%M") if schedule.daily_at else None,
                    schedule.event,
                    retry.attempts,
                    retry.backoff_seconds,
                    _now(),
                    _iso(next_due),
                ),
            )
        return _inserted(cursor)

    def get(self, task_id: int) -> Task | None:
        rows = self._query("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return self._hydrate(rows[0]) if rows else None

    def by_name(self, name: str) -> Task | None:
        rows = self._query("SELECT * FROM tasks WHERE name = ?", (name,))
        return self._hydrate(rows[0]) if rows else None

    def list(self, state: TaskState | None = None) -> builtins.list[Task]:
        if state is None:
            rows = self._query(
                "SELECT * FROM tasks ORDER BY next_due IS NULL, next_due"
            )
        else:
            rows = self._query(
                "SELECT * FROM tasks WHERE state = ? "
                "ORDER BY next_due IS NULL, next_due",
                (state.value,),
            )
        return [self._hydrate(row) for row in rows]

    def due(self, now: datetime) -> builtins.list[Task]:
        rows = self._query(
            "SELECT * FROM tasks WHERE state != ? AND next_due IS NOT NULL "
            "AND next_due <= ? ORDER BY next_due",
            (TaskState.DISABLED.value, _iso(now)),
        )
        return [self._hydrate(row) for row in rows]

    def for_event(self, event: str) -> builtins.list[Task]:
        rows = self._query(
            "SELECT * FROM tasks WHERE event = ? AND state != ?",
            (event, TaskState.DISABLED.value),
        )
        return [self._hydrate(row) for row in rows]

    def set_state(self, task_id: int, state: TaskState) -> bool:
        with self._write() as connection:
            cursor = connection.execute(
                "UPDATE tasks SET state = ? WHERE id = ?", (state.value, task_id)
            )
        return cursor.rowcount > 0

    def set_schedule_position(
        self,
        task_id: int,
        *,
        next_due: datetime | None,
        last_run: datetime | None = None,
        last_outcome: Outcome | None = None,
    ) -> None:
        with self._write() as connection:
            connection.execute(
                "UPDATE tasks SET next_due = ?, last_run = COALESCE(?, last_run), "
                "last_outcome = COALESCE(?, last_outcome) WHERE id = ?",
                (
                    _iso(next_due),
                    _iso(last_run),
                    last_outcome.value if last_outcome else None,
                    task_id,
                ),
            )

    def delete(self, task_id: int) -> bool:
        with self._write() as connection:
            cursor = connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cursor.rowcount > 0

    # -- attempts ---------------------------------------------------------

    def add_attempt(
        self,
        task_id: int,
        *,
        attempt: int,
        outcome: Outcome,
        detail: str = "",
        duration_ms: float | None = None,
        trace: str | None = None,
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO task_attempts "
                "(task_id, at, attempt, outcome, detail, duration_ms, trace) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    _now(),
                    attempt,
                    outcome.value,
                    detail[:2000],
                    duration_ms,
                    trace,
                ),
            )
        return _inserted(cursor)

    def attempts(self, task_id: int, limit: int = 20) -> tuple[Attempt, ...]:
        rows = self._query(
            "SELECT * FROM task_attempts WHERE task_id = ? ORDER BY id DESC LIMIT ?",
            (task_id, limit),
        )
        return tuple(
            Attempt(
                id=int(row["id"]),
                task_id=task_id,
                at=_required(row["at"], "at"),
                attempt=int(row["attempt"]),
                outcome=Outcome(row["outcome"]),
                detail=row["detail"],
                duration_ms=row["duration_ms"],
                trace=row["trace"],
            )
            for row in rows
        )

    # -- internals --------------------------------------------------------

    def _query(self, sql: str, params: tuple = ()) -> builtins.list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql, params).fetchall()

    def _hydrate(self, row: sqlite3.Row) -> Task:
        task_id = int(row["id"])
        daily = row["daily_at"]
        schedule = Schedule(
            trigger=Trigger(row["trigger"]),
            # Nullable by design: only a `once` schedule has a moment.
            at=_parse(row["at"]),
            every=(
                timedelta(seconds=row["every_seconds"])
                if row["every_seconds"]
                else None
            ),
            daily_at=_time_of_day(daily),
            event=row["event"],
        )
        return Task(
            id=task_id,
            name=row["name"],
            action=row["action"],
            arguments=json.loads(row["arguments"]),
            schedule=schedule,
            state=TaskState(row["state"]),
            retry=Retry(
                attempts=int(row["retry_attempts"]),
                backoff_seconds=row["retry_backoff"],
            ),
            created_at=_required(row["created_at"], "created_at"),
            next_due=_parse(row["next_due"]),
            last_run=_parse(row["last_run"]),
            last_outcome=(
                Outcome(row["last_outcome"]) if row["last_outcome"] else None
            ),
            attempts=self.attempts(task_id),
        )
