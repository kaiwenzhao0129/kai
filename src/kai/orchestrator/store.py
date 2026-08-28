"""Run storage.

Shares the memory database file for the reason `planner/store.py` gives: Kai's
state stays one file, so backing it up remains a single `cp`. The tables are
this module's own.

## What survives a restart and what does not

Runs, their step records, and their proposals survive. **Confirmation tokens do
not** - `ToolManager` holds those in memory, so every token is void the moment
the backend restarts. That is correct rather than unfortunate: a token is a
statement that a human was just shown a summary, and after a restart that is no
longer a claim anyone can make.

A run reloaded in `awaiting_approval` therefore holds proposals whose tokens are
dead. `Orchestrator.approve` discovers this the honest way - the manager refuses
them - and the proposals are marked `expired` rather than silently retried.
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

from kai.orchestrator.models import (
    Proposal,
    ProposalState,
    Run,
    RunStatus,
    StepRecord,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id         INTEGER PRIMARY KEY,
    goal       TEXT NOT NULL,
    plan_id    INTEGER NOT NULL,
    status     TEXT NOT NULL DEFAULT 'running',
    stopped    TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    trace      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS runs_status ON runs (status, id DESC);

CREATE TABLE IF NOT EXISTS run_steps (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    description TEXT    NOT NULL,
    answer      TEXT    NOT NULL,
    tools_used  TEXT    NOT NULL DEFAULT '[]',
    stopped     TEXT,
    created_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS run_steps_run ON run_steps (run_id, position);

CREATE TABLE IF NOT EXISTS run_proposals (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    tool       TEXT    NOT NULL,
    arguments  TEXT    NOT NULL DEFAULT '{}',
    permission TEXT    NOT NULL,
    summary    TEXT    NOT NULL,
    token      TEXT    NOT NULL,
    state      TEXT    NOT NULL DEFAULT 'queued',
    detail     TEXT,
    created_at TEXT    NOT NULL,
    target     TEXT
);
CREATE INDEX IF NOT EXISTS run_proposals_run ON run_proposals (run_id, id);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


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
            # Before the script: SCHEMA has gained a column, and on a database
            # written by an older Kai it does not exist yet.
            self._migrate()
            self._connection.executescript(SCHEMA)
            self._connection.commit()

    def _migrate(self) -> None:
        """Add columns a database from an earlier Kai will not have."""
        present = self._connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'runs'"
        ).fetchone()
        if present is None:
            return
        columns = {
            row["name"] for row in self._connection.execute("PRAGMA table_info(runs)")
        }
        if "trace" not in columns:
            self._connection.execute(
                "ALTER TABLE runs ADD COLUMN trace TEXT NOT NULL DEFAULT ''"
            )

        proposals = self._connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name = 'run_proposals'"
        ).fetchone()
        if proposals is None:
            return
        columns = {
            row["name"]
            for row in self._connection.execute("PRAGMA table_info(run_proposals)")
        }
        if "target" not in columns:
            self._connection.execute("ALTER TABLE run_proposals ADD COLUMN target TEXT")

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

    # -- runs -------------------------------------------------------------

    def create_run(self, goal: str, plan_id: int, trace: str = "") -> int:
        stamp = _now()
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO runs (goal, plan_id, status, created_at, updated_at, "
                " trace) VALUES (?, ?, ?, ?, ?, ?)",
                (goal, plan_id, RunStatus.RUNNING.value, stamp, stamp, trace),
            )
        return _inserted(cursor)

    def set_run_status(
        self, run_id: int, status: RunStatus, stopped: str | None = None
    ) -> bool:
        with self._write() as connection:
            cursor = connection.execute(
                "UPDATE runs SET status = ?, stopped = ?, updated_at = ? WHERE id = ?",
                (status.value, stopped, _now(), run_id),
            )
        return cursor.rowcount > 0

    def get_run(self, run_id: int) -> Run | None:
        rows = self._query("SELECT * FROM runs WHERE id = ?", (run_id,))
        if not rows:
            return None
        return self._hydrate(rows[0])

    def list_runs(self, status: RunStatus | None, limit: int) -> list[Run]:
        if status is None:
            rows = self._query("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self._query(
                "SELECT * FROM runs WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status.value, limit),
            )
        return [self._hydrate(row) for row in rows]

    def _hydrate(self, row: sqlite3.Row) -> Run:
        run_id = int(row["id"])
        return Run(
            id=run_id,
            goal=row["goal"],
            plan_id=int(row["plan_id"]),
            status=RunStatus(row["status"]),
            stopped=row["stopped"],
            trace=row["trace"] or "",
            created_at=_parse(row["created_at"]),
            updated_at=_parse(row["updated_at"]),
            steps=self._steps(run_id),
            proposals=self._proposals(run_id),
        )

    # -- step records -----------------------------------------------------

    def add_step(
        self,
        run_id: int,
        position: int,
        description: str,
        answer: str,
        tools_used: Sequence[str],
        stopped: str | None,
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO run_steps "
                "(run_id, position, description, answer, tools_used, stopped, "
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    position,
                    description,
                    answer,
                    json.dumps(list(tools_used)),
                    stopped,
                    _now(),
                ),
            )
        return _inserted(cursor)

    def _steps(self, run_id: int) -> tuple[StepRecord, ...]:
        rows = self._query(
            "SELECT * FROM run_steps WHERE run_id = ? ORDER BY position, id",
            (run_id,),
        )
        return tuple(
            StepRecord(
                id=int(row["id"]),
                run_id=run_id,
                position=int(row["position"]),
                description=row["description"],
                answer=row["answer"],
                tools_used=tuple(json.loads(row["tools_used"])),
                stopped=row["stopped"],
                created_at=_parse(row["created_at"]),
            )
            for row in rows
        )

    # -- proposals --------------------------------------------------------

    def add_proposal(
        self,
        run_id: int,
        tool: str,
        arguments: Mapping[str, Any],
        permission: str,
        summary: str,
        token: str,
        target: str | None = None,
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO run_proposals "
                "(run_id, tool, arguments, permission, summary, token, state, "
                " created_at, target) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    tool,
                    json.dumps(dict(arguments), default=str),
                    permission,
                    summary,
                    token,
                    ProposalState.QUEUED.value,
                    _now(),
                    target,
                ),
            )
        return _inserted(cursor)

    def set_proposal_state(
        self, proposal_id: int, state: ProposalState, detail: str | None = None
    ) -> bool:
        with self._write() as connection:
            cursor = connection.execute(
                "UPDATE run_proposals SET state = ?, detail = ? WHERE id = ?",
                (state.value, detail, proposal_id),
            )
        return cursor.rowcount > 0

    def _proposals(self, run_id: int) -> tuple[Proposal, ...]:
        rows = self._query(
            "SELECT * FROM run_proposals WHERE run_id = ? ORDER BY id", (run_id,)
        )
        return tuple(
            Proposal(
                id=int(row["id"]),
                run_id=run_id,
                tool=row["tool"],
                arguments=json.loads(row["arguments"]),
                permission=row["permission"],
                summary=row["summary"],
                token=row["token"],
                state=ProposalState(row["state"]),
                detail=row["detail"],
                created_at=_parse(row["created_at"]),
                target=row["target"],
            )
            for row in rows
        )
