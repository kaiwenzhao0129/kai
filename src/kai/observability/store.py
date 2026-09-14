"""Generations and check results, on disk.

Shares the memory database, as every other store does. Both tables are
append-only for the reason `governance/store.py` gives: a record that some code
path can rewrite is a story rather than a record.

The point of keeping check results rather than just printing them is that a
regression is a *change*. One run saying FAIL tells you something is wrong now;
a row saying it passed yesterday tells you when it broke.
"""

from __future__ import annotations

import builtins
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from kai.observability.models import CheckResult, Generation, Verdict

SCHEMA = """
CREATE TABLE IF NOT EXISTS generations (
    id            INTEGER PRIMARY KEY,
    at            TEXT    NOT NULL,
    trace         TEXT,
    node          TEXT    NOT NULL DEFAULT '',
    model         TEXT    NOT NULL,
    duration_ms   REAL,
    tokens        INTEGER,
    prompt_tokens INTEGER,
    ok            INTEGER NOT NULL DEFAULT 1,
    error         TEXT
);
CREATE INDEX IF NOT EXISTS generations_at ON generations (at DESC);
CREATE INDEX IF NOT EXISTS generations_trace ON generations (trace, id);

CREATE TABLE IF NOT EXISTS check_results (
    id          INTEGER PRIMARY KEY,
    at          TEXT    NOT NULL,
    name        TEXT    NOT NULL,
    verdict     TEXT    NOT NULL,
    expected    TEXT    NOT NULL DEFAULT '',
    observed    TEXT    NOT NULL DEFAULT '',
    duration_ms REAL
);
CREATE INDEX IF NOT EXISTS check_results_name ON check_results (name, id DESC);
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

    # -- generations ------------------------------------------------------

    def add_generation(
        self,
        *,
        model: str,
        node: str = "",
        trace: str | None = None,
        duration_ms: float | None = None,
        tokens: int | None = None,
        prompt_tokens: int | None = None,
        ok: bool = True,
        error: str | None = None,
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO generations "
                "(at, trace, node, model, duration_ms, tokens, prompt_tokens, ok, "
                " error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _now(),
                    trace,
                    node,
                    model,
                    duration_ms,
                    tokens,
                    prompt_tokens,
                    int(ok),
                    error,
                ),
            )
        return _inserted(cursor)

    def generations(
        self, *, trace: str | None = None, model: str | None = None, limit: int = 100
    ) -> list[Generation]:
        clauses: builtins.list[str] = []
        params: builtins.list[object] = []
        if trace is not None:
            clauses.append("trace = ?")
            params.append(trace)
        if model is not None:
            clauses.append("model = ?")
            params.append(model)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._connection.execute(
                f"SELECT * FROM generations {where} ORDER BY id DESC LIMIT ?",
                tuple(params),
            ).fetchall()
        return [
            Generation(
                id=int(row["id"]),
                at=_required(row["at"], "at"),
                trace=row["trace"],
                node=row["node"],
                model=row["model"],
                duration_ms=row["duration_ms"],
                tokens=row["tokens"],
                prompt_tokens=row["prompt_tokens"],
                ok=bool(row["ok"]),
                error=row["error"],
            )
            for row in rows
        ]

    def generation_summary(self, since: datetime) -> list[dict]:
        """Per model: how many, how slow, how many tokens, how many failed.

        `COALESCE` on the sums because both token columns are nullable - a
        backend that does not report counts leaves them NULL, and `SUM` over
        nothing but NULLs is NULL rather than 0. Reporting "no tokens" as an
        absent number rather than zero would be more honest in the abstract and
        useless on a dashboard, where the question is "how much has this cost
        me" and the answer needs to add up.

        Grouped in SQL rather than in Python because the interesting version of
        this question is asked over a window that does not fit in memory once
        Kai has been running for a year.
        """
        with self._lock:
            rows = self._connection.execute(
                "SELECT model, COUNT(*) AS calls, "
                "       AVG(duration_ms) AS avg_ms, "
                "       MAX(duration_ms) AS max_ms, "
                "       COALESCE(SUM(tokens), 0) AS tokens, "
                "       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens, "
                "       SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS failures "
                "FROM generations WHERE at >= ? GROUP BY model ORDER BY calls DESC",
                (since.isoformat(),),
            ).fetchall()
        return [dict(row) for row in rows]

    # -- checks -----------------------------------------------------------

    def add_check(
        self,
        *,
        name: str,
        verdict: Verdict,
        expected: str,
        observed: str,
        duration_ms: float | None = None,
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                "INSERT INTO check_results "
                "(at, name, verdict, expected, observed, duration_ms) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (_now(), name, verdict.value, expected, observed, duration_ms),
            )
        return _inserted(cursor)

    def checks(self, *, name: str | None = None, limit: int = 100) -> list[CheckResult]:
        where = "WHERE name = ?" if name else ""
        params: builtins.list[object] = [name] if name else []
        params.append(limit)
        with self._lock:
            rows = self._connection.execute(
                f"SELECT * FROM check_results {where} ORDER BY id DESC LIMIT ?",
                tuple(params),
            ).fetchall()
        return [self._to_check(row) for row in rows]

    def check_names_seen(self) -> builtins.list[str]:
        """Every check name that appears in the record.

        From the data rather than from the registry, and that is the whole
        point of having it: a check deleted from `BUILTIN`, or one that has
        started throwing before it can report, is exactly the case worth
        noticing - and a registry cannot notice its own absence.
        """
        return [
            row["name"]
            for row in self._query_checks(
                "SELECT DISTINCT name FROM check_results ORDER BY name"
            )
        ]

    def _query_checks(self, sql: str) -> builtins.list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql).fetchall()

    def latest_checks(self) -> list[CheckResult]:
        """The most recent result for each check. What a dashboard shows."""
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM check_results WHERE id IN "
                "(SELECT MAX(id) FROM check_results GROUP BY name) ORDER BY name"
            ).fetchall()
        return [self._to_check(row) for row in rows]

    def failing_since(self, name: str) -> datetime | None:
        """When this check started failing, or `None` if it is not.

        The sentence worth having. "brain-answers is failing" says something is
        wrong now; "brain-answers has been failing for 25 hours" is what tells
        you the model server went down after a reboot and nobody noticed.

        Walks back from the latest result to the first FAIL in the current run
        of them. A SKIPPED in between does not end the run - a check that could
        not look has not recovered, it just could not tell.
        """
        rows = self._connection.execute(
            "SELECT at, verdict FROM check_results WHERE name = ? "
            "ORDER BY id DESC LIMIT 200",
            (name,),
        ).fetchall()
        if not rows or rows[0]["verdict"] != Verdict.FAIL.value:
            return None

        started = rows[0]["at"]
        for row in rows:
            if row["verdict"] == Verdict.PASS.value:
                break
            if row["verdict"] == Verdict.FAIL.value:
                started = row["at"]
        return _parse(started)

    @staticmethod
    def _to_check(row: sqlite3.Row) -> CheckResult:
        return CheckResult(
            id=int(row["id"]),
            at=_required(row["at"], "at"),
            name=row["name"],
            verdict=Verdict(row["verdict"]),
            expected=row["expected"],
            observed=row["observed"],
            duration_ms=row["duration_ms"],
        )
