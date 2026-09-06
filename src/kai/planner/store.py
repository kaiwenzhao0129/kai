"""Plan storage.

Shares the memory database file deliberately. Kai's state stays one file, so
backing it up remains a single `cp` - the property `docs/memory.md` argues for.
The tables are the planner's own; memory does not know they exist and does not
read them.
"""

from __future__ import annotations

import builtins
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from kai.errors import PlannerError
from kai.logging import get_logger
from kai.planner.models import Plan, PlanStatus, Step, StepStatus

log = get_logger(__name__)

INDEXES = """
-- Applied after `_migrate`, not inside SCHEMA. An index over a column that a
-- migration is about to add cannot be created before it exists, and SCHEMA runs
-- first - which is exactly the failure this ordering avoids.
--
-- Nullable and no foreign key: most plans have no conversation, and one made by
-- a scheduled task at three in the morning never will. A reference would also
-- tie a plan's lifetime to a conversation's, which is backwards - the plan is
-- the thing with the longer life.
CREATE INDEX IF NOT EXISTS plans_conversation
    ON plans (conversation_id, updated_at DESC);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
    id              INTEGER PRIMARY KEY,
    goal            TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'active',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    conversation_id INTEGER
);


CREATE TABLE IF NOT EXISTS plan_steps (
    id          INTEGER PRIMARY KEY,
    plan_id     INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    description TEXT    NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'pending',
    notes       TEXT,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS plan_steps_plan ON plan_steps (plan_id, position);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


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
            self._migrate()
            self._connection.executescript(INDEXES)
            self._connection.commit()

    def _migrate(self) -> None:
        """Add `plans.conversation_id` to a database that predates Module 26.

        Same shape as `audit_log.trace`: look, add, log. Old plans read back
        with `None`, which is the truthful answer - they were made before
        anything recorded where they came from, and guessing would be worse.
        """
        columns = {
            row["name"] for row in self._connection.execute("PRAGMA table_info(plans)")
        }
        if "conversation_id" not in columns:
            log.info("adding plans.conversation_id to an existing database")
            self._connection.execute(
                "ALTER TABLE plans ADD COLUMN conversation_id INTEGER"
            )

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
                raise PlannerError(str(exc)) from exc

    def _query(self, sql: str, params: tuple = ()) -> builtins.list[sqlite3.Row]:
        with self._lock:
            try:
                return self._connection.execute(sql, params).fetchall()
            except sqlite3.Error as exc:
                raise PlannerError(str(exc)) from exc

    def create_plan(
        self, goal: str, steps: list[str], conversation_id: int | None = None
    ) -> int:
        now = _now()
        with self._write() as connection:
            plan_id = int(
                connection.execute(
                    "INSERT INTO plans"
                    " (goal, status, created_at, updated_at, conversation_id)"
                    " VALUES (?, 'active', ?, ?, ?) RETURNING id",
                    (goal, now, now, conversation_id),
                ).fetchone()["id"]
            )
            connection.executemany(
                "INSERT INTO plan_steps"
                " (plan_id, position, description, status, created_at, updated_at)"
                " VALUES (?, ?, ?, 'pending', ?, ?)",
                [
                    (plan_id, index, description, now, now)
                    for index, description in enumerate(steps)
                ],
            )
        return plan_id

    def get_plan(self, plan_id: int) -> Plan | None:
        rows = self._query("SELECT * FROM plans WHERE id = ?", (plan_id,))
        if not rows:
            return None
        return self._assemble(rows[0])

    def list_plans(
        self,
        status: PlanStatus | None,
        limit: int,
        conversation_id: int | None = None,
        scoped: bool = False,
    ) -> list[Plan]:
        """Plans, newest first.

        `scoped` asks for one conversation's work *plus* work belonging to no
        conversation. Not a strict filter: a plan from `POST /plans` or from a
        scheduled task has no conversation, and hiding it would make Kai forget
        things it is genuinely in the middle of - a worse failure than the one
        scoping exists to fix, and a silent one.
        """
        sql = "SELECT * FROM plans"
        where: list[str] = []
        params: list = []
        if status is not None:
            where.append("status = ?")
            params.append(status.value)
        if scoped:
            where.append("(conversation_id IS NULL OR conversation_id = ?)")
            params.append(conversation_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        return [self._assemble(row) for row in self._query(sql, tuple(params))]

    def _assemble(self, row: sqlite3.Row) -> Plan:
        steps = self._query(
            "SELECT * FROM plan_steps WHERE plan_id = ? ORDER BY position",
            (row["id"],),
        )
        return Plan(
            id=row["id"],
            goal=row["goal"],
            conversation_id=row["conversation_id"],
            status=PlanStatus(row["status"]),
            created_at=_parse(row["created_at"]),
            updated_at=_parse(row["updated_at"]),
            steps=tuple(
                Step(
                    id=step["id"],
                    plan_id=step["plan_id"],
                    position=step["position"],
                    description=step["description"],
                    status=StepStatus(step["status"]),
                    notes=step["notes"],
                    created_at=_parse(step["created_at"]),
                    updated_at=_parse(step["updated_at"]),
                )
                for step in steps
            ),
        )

    def set_step(
        self, step_id: int, status: StepStatus, notes: str | None
    ) -> int | None:
        """Update a step and touch its plan. Returns the plan id."""
        rows = self._query("SELECT plan_id FROM plan_steps WHERE id = ?", (step_id,))
        if not rows:
            return None
        plan_id = int(rows[0]["plan_id"])
        now = _now()
        with self._write() as connection:
            connection.execute(
                "UPDATE plan_steps SET status = ?, notes = COALESCE(?, notes),"
                " updated_at = ? WHERE id = ?",
                (status.value, notes, now, step_id),
            )
            connection.execute(
                "UPDATE plans SET updated_at = ? WHERE id = ?", (now, plan_id)
            )
        return plan_id

    def set_plan_status(self, plan_id: int, status: PlanStatus) -> bool:
        with self._write() as connection:
            return (
                connection.execute(
                    "UPDATE plans SET status = ?, updated_at = ? WHERE id = ?",
                    (status.value, _now(), plan_id),
                ).rowcount
                > 0
            )

    def add_step(self, plan_id: int, description: str) -> int | None:
        rows = self._query("SELECT id FROM plans WHERE id = ?", (plan_id,))
        if not rows:
            return None
        position = self._query(
            "SELECT COALESCE(MAX(position) + 1, 0) AS n FROM plan_steps"
            " WHERE plan_id = ?",
            (plan_id,),
        )[0]["n"]
        now = _now()
        with self._write() as connection:
            return int(
                connection.execute(
                    "INSERT INTO plan_steps (plan_id, position, description,"
                    " status, created_at, updated_at)"
                    " VALUES (?, ?, ?, 'pending', ?, ?) RETURNING id",
                    (plan_id, position, description, now, now),
                ).fetchone()["id"]
            )
