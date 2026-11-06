"""SQLite storage.

One file, chosen deliberately. Everything Kai remembers lives in
`{data_dir}/memory.db`, so backing it up is `cp memory.db elsewhere` and
inspecting it is `sqlite3 memory.db`. Since backups are declined for this
deployment, the recovery story being trivial matters more, not less.

Search uses FTS5, which ships with SQLite. That keeps Kai's most useful feature
dependency-free; embeddings can come later without changing the interface.
"""

from __future__ import annotations

import builtins
import sqlite3
import struct
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from kai.errors import MemoryError as KaiMemoryError
from kai.logging import get_logger
from kai.memory.models import Conversation, Kind, Record, Scope, Turn

log = get_logger(__name__)

UNATTRIBUTED = "unknown"
"""Where a memory stored with no source is recorded as having come from.

All of them collapse to this one row, so unattributed repeats cannot be
shown to be independent and do not count as though they were."""

SCHEMA_VERSION = 10
"""10 added persistent owner control over automatic memory distillation.

9 added a shared daily conversation pointer and optional turn device label.
Both are local SQLite data; existing turns retain an unknown device label.

8 added `turn_vectors`: optional local embeddings for semantic episodic
recall. The table is created if absent; existing turns remain available to
keyword search and are embedded asynchronously by the consolidation worker.

7 added `forgotten_sources`: where a forgotten memory came from, so the
conversation it was distilled out of is not distilled again. Before it, forgetting
a summary made its conversation "owed" (`settled_conversations` looks for a
summary) and the next consolidation wrote the forgotten memory straight back -
2026-09-29, the owner deleted "moving to UCSD" and it returned within the hour.
A new table, created if absent; nothing to migrate.

6 added `memories.persona_id`, NULL meaning shared - which is what every
existing memory is, so the `ALTER` needs no backfill.

5 added `memory_evidence` and the `memories.evidence` count it summarises.
Both need backfilling: every memory that already exists was observed at least
once, and a count that started at zero for them would say the opposite of what
is true. Backfilled from each memory's own `source`, which is exactly the one
observation that is known to have happened.

2 added `memory_vectors`. The table is created if absent, and an absent row
means "not embedded yet", so an existing database needs no migration - it
simply has nothing indexed until something embeds it.

4 added `memories.confirmed_at`, which an existing table needs adding by
`ALTER`: `CREATE TABLE IF NOT EXISTS` does nothing to a table that is already
there. Backfilled to `created_at`, because everything stored before the
distinction existed was stored by a person or by a caller acting for one.

3 added `turns_fts`. This one *does* need a migration, and the difference is
worth stating: an empty vector table means "nothing embedded yet" and degrades
to keyword search, while an empty full-text index means "you said that and Kai
cannot find it" - silently, and only for the messages that predate the index.
So the rebuild below runs once, on the version bump."""

SCHEMA = """
-- `confirmed_at` NULL means Kai inferred this and nobody has agreed to it yet.
-- Only preferences are gated on it: a preference shapes *every* reply, so one
-- inferred from a passing remark would quietly redefine how Kai behaves, which
-- `specs/phase-4.md` forbids outright. A fact is a recollection and needs no
-- such permission.
--
-- Kept outside the statement on purpose: SQLite stores this text verbatim and
-- re-parses it on ALTER TABLE ... DROP COLUMN, where an inline comment fails
-- with "incomplete input".
CREATE TABLE IF NOT EXISTS memories (
    id         INTEGER PRIMARY KEY,
    kind       TEXT    NOT NULL,
    content    TEXT    NOT NULL,
    subject    TEXT,
    importance INTEGER NOT NULL DEFAULT 1,
    source     TEXT,
    created_at TEXT    NOT NULL,
    updated_at TEXT    NOT NULL,
    confirmed_at TEXT,
    evidence   INTEGER NOT NULL DEFAULT 1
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

-- Vectors live beside the memories rather than inside them: a memory is
-- meaningful without one, and every memory written before embeddings were
-- switched on has none. A missing row means "not embedded yet", which is why
-- this is a separate table and not a nullable column.
CREATE TABLE IF NOT EXISTS memory_vectors (
    memory_id  INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
    model      TEXT    NOT NULL,
    dimensions INTEGER NOT NULL,
    vector     BLOB    NOT NULL,
    created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS memory_vectors_model ON memory_vectors (model);

-- How many *distinct* occasions produced this memory.
--
-- The count, not the rows, is what anything reads, and it is recomputed from
-- this table on every write rather than incremented - so it cannot drift from
-- the thing it summarises.
--
-- A source appears at most once, and that is the whole safety property.
-- `Memory.distil` is idempotent only "in practice": distilling one
-- conversation twice produces near-duplicates when the model rephrases, and a
-- naive counter would let a single conversation climb to the promotion
-- threshold on its own. `specs/phase-4.md` forbids exactly that - "no single
-- conversation may permanently redefine Kai" - so the primary key enforces it
-- instead of a caller remembering to.
--
-- A memory stored with no source collapses to one row under 'unknown'. An
-- unattributed repeat cannot be shown to be independent, so it does not count
-- as though it were.
CREATE TABLE IF NOT EXISTS memory_evidence (
    memory_id INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    source    TEXT    NOT NULL,
    first_at  TEXT    NOT NULL,
    PRIMARY KEY (memory_id, source)
) WITHOUT ROWID;

-- Editing a memory's text invalidates its vector. Without this, recall would
-- keep matching the words the memory used to contain - a bug that would look
-- like Kai remembering something you had corrected.
CREATE TRIGGER IF NOT EXISTS memory_vectors_stale
AFTER UPDATE OF content ON memories BEGIN
    DELETE FROM memory_vectors WHERE memory_id = old.id;
END;

-- Sources of memories someone forgot. A conversation listed here is never
-- distilled again: forgetting has to stick.
CREATE TABLE IF NOT EXISTS forgotten_sources (
    source       TEXT PRIMARY KEY,
    forgotten_at TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS conversations (
    id         INTEGER PRIMARY KEY,
    title      TEXT,
    started_at TEXT NOT NULL
);

-- One server-owned daily conversation pointer shared by signed-in browsers.
CREATE TABLE IF NOT EXISTS active_conversations (
    day TEXT PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    updated_at TEXT NOT NULL
);

-- Persistent owner-controlled settings for automatic memory behavior.
CREATE TABLE IF NOT EXISTS memory_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS turns (
    id              INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT    NOT NULL,
    content         TEXT    NOT NULL,
    created_at      TEXT    NOT NULL,
    device_id       TEXT
);
CREATE INDEX IF NOT EXISTS turns_conversation ON turns (conversation_id, id);

-- Episodic vectors are optional and model-scoped; absent rows remain searchable
-- through FTS while the local embedder is unavailable.
CREATE TABLE IF NOT EXISTS turn_vectors (
    turn_id INTEGER PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    vector BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS turn_vectors_model ON turn_vectors(model);

-- The same external-content arrangement for what was actually said. Memories
-- are distilled and searchable; turns were neither, so "what did I say about
-- the eGPU in August" had no answer - `recall_conversations` could list and
-- read, and not find.
--
-- No update trigger, unlike memories: a turn is written once and never edited.
-- Adding one for symmetry would be dead weight pretending to be careful.
CREATE VIRTUAL TABLE IF NOT EXISTS turns_fts USING fts5(
    content, content='turns', content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS turns_ai AFTER INSERT ON turns BEGIN
    INSERT INTO turns_fts(rowid, content) VALUES (new.id, new.content);
END;

-- Fires on a foreign-key cascade too, so deleting a conversation takes its
-- messages out of the index rather than leaving them findable. Verified rather
-- than assumed, and there is a test - a search index that outlives a deletion
-- would quietly undo the only reason anybody deletes a conversation.
CREATE TRIGGER IF NOT EXISTS turns_ad AFTER DELETE ON turns BEGIN
    INSERT INTO turns_fts(turns_fts, rowid, content)
    VALUES ('delete', old.id, old.content);
END;
"""


def pack_vector(vector: Sequence[float]) -> bytes:
    """Serialise a vector for storage.

    Explicit little-endian float32 rather than `array.tobytes()`, which uses
    native byte order: the point of a single-file database is that copying the
    file is the whole backup story, and a file that decodes differently on a
    different machine quietly breaks that promise. Float32 because embedding
    models emit far less precision than a float64 would preserve, and the file
    would be twice the size for none of it.
    """
    return struct.pack(f"<{len(vector)}f", *vector)


def unpack_vector(blob: bytes) -> tuple[float, ...]:
    return struct.unpack(f"<{len(blob) // 4}f", blob)


def _bound(moment: datetime) -> str:
    """A time-window bound, in the spelling the stored timestamps use.

    Rows are written by `_now()` and are therefore always UTC in `isoformat()`
    spelling, which is what lets SQLite compare them as the strings they are
    stored as. A caller's bound need not be: the diary builds day windows at
    *local* midnight, and comparing

        2026-08-25T00:00:00-07:00   (the bound)
        2026-08-25T06:36:04+00:00   (a stored turn, seven hours earlier)

    lexicographically compares "00" against "06" and concludes the turn is
    later, which is the opposite of true. The offsets make the two strings
    incomparable while leaving them looking comparable.

    Normalising here rather than at the call sites keeps the invariant that the
    comparison depends on true for both sides of it, whoever is asking. A naive
    datetime is read as UTC, which is what a bare timestamp means everywhere
    else in this module.
    """
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC).isoformat()
    return moment.astimezone(UTC).isoformat()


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
            was = self._connection.execute("PRAGMA user_version").fetchone()[0]
            self._connection.executescript(SCHEMA)
            columns = {
                row["name"]
                for row in self._connection.execute("PRAGMA table_info(memories)")
            }
            if "confirmed_at" not in columns:
                # Checked rather than version-gated. A database can reach this
                # line at any earlier version, and asking the table what it has
                # is both cheaper and harder to get wrong than reasoning about
                # which versions had which column.
                self._connection.execute(
                    "ALTER TABLE memories ADD COLUMN confirmed_at TEXT"
                )
                self._connection.execute(
                    "UPDATE memories SET confirmed_at = created_at"
                )
                log.info("existing memories marked confirmed (schema %s -> 4)", was)
            turn_columns = {
                row["name"]
                for row in self._connection.execute("PRAGMA table_info(turns)")
            }
            if "persona_id" not in turn_columns:
                # Attribution only: which persona spoke. Memories stay shared,
                # so nothing else gains the column.
                self._connection.execute("ALTER TABLE turns ADD COLUMN persona_id TEXT")
            if "device_id" not in turn_columns:
                self._connection.execute("ALTER TABLE turns ADD COLUMN device_id TEXT")
            if "evidence" not in columns:
                # Asked of the table rather than version-gated, for the reason
                # `confirmed_at` gives above.
                self._connection.execute(
                    "ALTER TABLE memories ADD COLUMN evidence "
                    "INTEGER NOT NULL DEFAULT 1"
                )
            if "persona_id" not in columns:
                # NULL is shared, and every memory so far is: no backfill.
                self._connection.execute(
                    "ALTER TABLE memories ADD COLUMN persona_id TEXT"
                )
            if was < 5:
                # Every existing memory was observed at least once, from its
                # own source. Seeding that is not cosmetic: an empty evidence
                # table would say each of them had been observed zero times,
                # and `evidence` is recomputed from this table on every write -
                # so the first touch of an old memory would *lower* its count
                # to one from whatever the column said.
                self._connection.execute(
                    """
                    INSERT OR IGNORE INTO memory_evidence
                        (memory_id, source, first_at)
                    SELECT id, COALESCE(source, 'unknown'), created_at
                      FROM memories
                    """
                )
                self._connection.execute(
                    """
                    UPDATE memories SET evidence = (
                        SELECT COUNT(*) FROM memory_evidence
                         WHERE memory_evidence.memory_id = memories.id
                    )
                    """
                )
                log.info("seeded evidence for existing memories (schema %s -> 5)", was)
            if was < 3:
                # The triggers only index turns written from now on, so every
                # message that predates the index would be silently
                # unsearchable. `rebuild` fills it from the content table.
                # Gated on the version rather than on whether the index looks
                # empty, so it runs exactly once and a genuinely empty database
                # does not pay for it on every open.
                self._connection.execute(
                    "INSERT INTO turns_fts(turns_fts) VALUES ('rebuild')"
                )
                log.info("indexed existing turns for search (schema %s -> 3)", was)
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

    def automatic_learning_enabled(self) -> bool:
        """Whether conversational distillation may create long-term memories.

        Missing settings preserve the historical default (enabled). This does
        not affect explicit user memory writes or erase existing data.
        """
        rows = self._query(
            "SELECT value FROM memory_settings WHERE key = ?",
            ("automatic_learning",),
        )
        return not rows or rows[0]["value"] == "enabled"

    def set_automatic_learning_enabled(self, enabled: bool) -> None:
        value = "enabled" if enabled else "paused"
        with self._write() as connection:
            connection.execute(
                """INSERT INTO memory_settings (key, value)
                   VALUES ('automatic_learning', ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (value,),
            )

    def checkpoint(self) -> tuple[int, int, int]:
        """Flush committed WAL pages before an orderly process stop."""
        with self._lock:
            row = self._connection.execute("PRAGMA wal_checkpoint(FULL)").fetchone()
            return tuple(row) if row is not None else (0, 0, 0)

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._connection
                self._connection.commit()
            except sqlite3.Error as exc:
                self._connection.rollback()
                raise KaiMemoryError(str(exc)) from exc

    def _query(self, sql: str, params: tuple = ()) -> builtins.list[sqlite3.Row]:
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
        confirmed: bool = True,
        persona_id: str | None = None,
    ) -> int:
        """Insert, or bump an existing identical memory. Returns its id.

        An identical memory arrived at under a *different* persona becomes
        shared: said to two characters, it is about the user, not about either
        of them. The same persona again keeps its scope.

        `confirmed=False` records something Kai inferred that nobody has agreed
        to. On conflict the stored confirmation is kept rather than lowered: a
        preference a person already agreed to does not become unconfirmed
        because the model happened to infer it again.
        """
        now = _now()
        with self._write() as connection:
            cursor = connection.execute(
                """
                INSERT INTO memories
                    (kind, content, subject, importance, source, created_at,
                     updated_at, confirmed_at, persona_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (kind, content) DO UPDATE SET
                    importance = MAX(memories.importance, excluded.importance),
                    subject    = COALESCE(excluded.subject, memories.subject),
                    updated_at = excluded.updated_at,
                    confirmed_at = COALESCE(
                        memories.confirmed_at, excluded.confirmed_at
                    ),
                    persona_id = CASE
                        WHEN memories.persona_id IS excluded.persona_id
                        THEN memories.persona_id
                        ELSE NULL
                    END
                RETURNING id
                """,
                (
                    kind.value,
                    content,
                    subject,
                    importance,
                    source,
                    now,
                    now,
                    now if confirmed else None,
                    persona_id,
                ),
            )
            return int(cursor.fetchone()["id"])

    def widen_memory(self, memory_id: int) -> None:
        """Make a persona's memory shared: it was arrived at under another."""
        with self._write() as connection:
            connection.execute(
                "UPDATE memories SET persona_id = NULL WHERE id = ?", (memory_id,)
            )

    def confirm_memory(self, memory_id: int) -> bool:
        """Agree that this may act. Returns whether there was one to agree to.

        Idempotent, and never un-confirms: `COALESCE` keeps the original moment
        of agreement, because when somebody first agreed is the interesting
        fact and re-agreeing is not an event.
        """
        with self._write() as connection:
            cursor = connection.execute(
                "UPDATE memories SET confirmed_at = COALESCE(confirmed_at, ?) "
                "WHERE id = ?",
                (_now(), memory_id),
            )
            return cursor.rowcount > 0

    def unconfirmed(self, kind: Kind | None, limit: int) -> list[Record]:
        """What Kai inferred and nobody has agreed to, newest first."""
        sql = "SELECT * FROM memories WHERE confirmed_at IS NULL"
        params: list = []
        if kind is not None:
            sql += " AND kind = ?"
            params.append(kind.value)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [_record(row) for row in self._query(sql, tuple(params))]

    def record_evidence(self, memory_id: int, source: str | None) -> int:
        """Note that this memory was arrived at again, and from where.

        Returns the number of *distinct* sources it has now. The count is
        recomputed from `memory_evidence` rather than incremented, so it is a
        summary of the rows and cannot disagree with them - which matters
        because the promotion threshold reads the column and the safety
        argument lives in the rows.

        A repeat from a source already recorded changes nothing, by primary
        key. That is what makes one conversation worth one piece of evidence
        however many times it is distilled.
        """
        with self._write() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_evidence (memory_id, source, first_at)
                VALUES (?, ?, ?)
                """,
                (memory_id, source or UNATTRIBUTED, _now()),
            )
            cursor = connection.execute(
                """
                UPDATE memories SET evidence = (
                    SELECT COUNT(*) FROM memory_evidence
                     WHERE memory_evidence.memory_id = ?
                )
                WHERE id = ?
                RETURNING evidence
                """,
                (memory_id, memory_id),
            )
            row = cursor.fetchone()
            return int(row["evidence"]) if row else 0

    def evidence_for(self, memory_id: int) -> list[str]:
        """The distinct sources this memory has been arrived at from.

        Served so that "seen three times" can be answered with *which three*.
        A count on its own is a number a person has to trust; the sources are
        the thing that makes it checkable.
        """
        return [
            row["source"]
            for row in self._query(
                "SELECT source FROM memory_evidence WHERE memory_id = ? "
                "ORDER BY first_at",
                (memory_id,),
            )
        ]

    def repeated(self, kind: Kind | None, minimum: int, limit: int) -> list[Record]:
        """Memories observed from at least `minimum` distinct sources.

        Confirmed only. A preference that is not yet allowed to shape a single
        reply has no business becoming part of who Kai is, however often it has
        been noticed - the two gates are deliberately in series.
        """
        sql = "SELECT * FROM memories WHERE evidence >= ? AND confirmed_at IS NOT NULL"
        params: list = [minimum]
        if kind is not None:
            sql += " AND kind = ?"
            params.append(kind.value)
        sql += " ORDER BY evidence DESC, importance DESC LIMIT ?"
        params.append(limit)
        return [_record(row) for row in self._query(sql, tuple(params))]

    def evidence_disagrees(self) -> list[tuple[int, int, int]]:
        """Memories whose `evidence` column is not what the rows say.

        Should always be empty. It exists because the column is a cache, and a
        cache nothing checks is a cache that is wrong for a week before anybody
        notices - which is the story of every entry in this repository's list
        of nine.
        """
        return [
            (row["id"], row["evidence"], row["actual"])
            for row in self._query(
                """
                SELECT m.id, m.evidence,
                       (SELECT COUNT(*) FROM memory_evidence e
                         WHERE e.memory_id = m.id) AS actual
                  FROM memories m
                 WHERE m.evidence != actual
                """
            )
        ]

    def summary_of(self, source: str) -> Record | None:
        """The summary already written for a conversation, if there is one."""
        rows = self._query(
            "SELECT * FROM memories WHERE kind = ? AND source = ? "
            "ORDER BY id DESC LIMIT 1",
            (Kind.SUMMARY.value, source),
        )
        return _record(rows[0]) if rows else None

    def rewrite_memory(self, memory_id: int, content: str) -> None:
        """Replace a memory's text and mark it as just written.

        For a conversation summarised again after it carried on: one summary
        per conversation, the latest. If the new text is word for word another
        memory's, only the timestamp moves - the unique index on
        `(kind, content)` would refuse the rest, and the point here is the
        date, which is what says the conversation is up to date."""
        with self._write() as connection:
            try:
                connection.execute(
                    "UPDATE memories SET content = ?, updated_at = ? WHERE id = ?",
                    (content, _now(), memory_id),
                )
            except sqlite3.IntegrityError:
                connection.execute(
                    "UPDATE memories SET updated_at = ? WHERE id = ?",
                    (_now(), memory_id),
                )

    def touch_memory(self, memory_id: int, importance: int) -> None:
        """Bump a memory that was just remembered again, differently worded.

        The same effect the `ON CONFLICT` in `add_memory` has for an identical
        string - higher importance wins, `updated_at` moves - reached by id
        instead of by content, because a near-duplicate has no identical string
        to conflict on.
        """
        with self._write() as connection:
            connection.execute(
                """
                UPDATE memories
                   SET importance = MAX(importance, ?), updated_at = ?
                 WHERE id = ?
                """,
                (importance, _now(), memory_id),
            )

    def get_memory(self, memory_id: int) -> Record | None:
        rows = self._query("SELECT * FROM memories WHERE id = ?", (memory_id,))
        return _record(rows[0]) if rows else None

    def all_memories(self) -> list[Record]:
        """Exportable long-term records, with their original timestamps."""
        return [
            _record(row)
            for row in self._query("SELECT * FROM memories ORDER BY created_at, id")
        ]

    def source_forgotten(self, source: str) -> bool:
        return bool(
            self._query("SELECT 1 FROM forgotten_sources WHERE source=?", (source,))
        )

    def forgotten_turn_dates(self) -> set:
        """Local dates whose generated diary could quote forgotten turns."""
        rows = self._query(
            "SELECT t.created_at FROM turns t JOIN forgotten_sources x "
            "ON x.source = 'conversation:' || t.conversation_id"
        )
        return {_parse(row["created_at"]).astimezone().date() for row in rows}

    def correct_memory(self, memory_id: int, content: str) -> bool:
        """A user correction replaces an inference and severs its old source."""
        with self._write() as connection:
            row = connection.execute(
                "SELECT source FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
            if row is None:
                return False
            source = row["source"]
            if source and source.startswith("conversation:"):
                self._suppress_source(connection, source, except_id=memory_id)
            now = _now()
            connection.execute(
                "UPDATE memories SET content = ?, source = ?, updated_at = ?, "
                "confirmed_at = ? WHERE id = ?",
                (content, f"user:correction:{now}", now, now, memory_id),
            )
            connection.execute(
                "DELETE FROM memory_evidence WHERE memory_id = ?", (memory_id,)
            )
            connection.execute(
                "INSERT INTO memory_evidence VALUES (?, ?, ?)",
                (memory_id, f"user:correction:{now}", now),
            )
            connection.execute(
                "UPDATE memories SET evidence = 1 WHERE id = ?", (memory_id,)
            )
            return True

    def _suppress_source(
        self, connection: sqlite3.Connection, source: str, *, except_id: int = -1
    ) -> None:
        """Prevent a forgotten conversation's turns and derivations resurfacing."""
        connection.execute(
            "INSERT OR IGNORE INTO forgotten_sources VALUES (?, ?)",
            (source, _now()),
        )
        connection.execute(
            "DELETE FROM memories WHERE id != ? AND (source = ? OR id IN "
            "(SELECT memory_id FROM memory_evidence WHERE source = ?))",
            (except_id, source, source),
        )

    def delete_memory(self, memory_id: int) -> bool:
        with self._write() as connection:
            # Where it came from, first: the evidence rows go with the memory.
            sources = [
                row[0]
                for row in connection.execute(
                    """
                    SELECT source FROM memories WHERE id = ?
                    UNION
                    SELECT source FROM memory_evidence WHERE memory_id = ?
                    """,
                    (memory_id, memory_id),
                )
                if row[0] and str(row[0]).startswith("conversation:")
            ]
            deleted = (
                connection.execute(
                    "DELETE FROM memories WHERE id = ?", (memory_id,)
                ).rowcount
                > 0
            )
            if deleted and sources:
                for source in sources:
                    self._suppress_source(connection, source)
            return deleted

    def search_memories(
        self, query: str, kind: Kind | None, limit: int, scope: Scope | None = None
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
        if scope is not None:
            sql += " AND (m.persona_id IS NULL OR m.persona_id IS ?)"
            params.append(scope.persona_id)
        sql += " ORDER BY bm25(memories_fts), m.importance DESC LIMIT ?"
        params.append(limit)
        return [_record(row) for row in self._query(sql, tuple(params))]

    # -- vectors ----------------------------------------------------------

    def set_vector(self, memory_id: int, model: str, vector: Sequence[float]) -> None:
        """Store or replace one memory's vector.

        Keyed by memory rather than by (memory, model): only one embedding
        model is in use at a time, and keeping several would mean a file that
        grows every time the model is changed. Switching models invalidates
        everything, which `clear_vectors` does explicitly.
        """
        with self._write() as connection:
            connection.execute(
                """
                INSERT INTO memory_vectors
                    (memory_id, model, dimensions, vector, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(memory_id) DO UPDATE SET
                    model = excluded.model,
                    dimensions = excluded.dimensions,
                    vector = excluded.vector,
                    created_at = excluded.created_at
                """,
                (memory_id, model, len(vector), pack_vector(vector), _now()),
            )

    def vectors(self, model: str) -> list[tuple[int, tuple[float, ...]]]:
        """Every stored vector for one model, as (memory id, vector).

        The whole set, because similarity search here is a linear scan - see
        `Memory.context_for`. Vectors from another model are excluded rather
        than compared, since a similarity between two different embedding
        spaces is a meaningless number that would still sort.
        """
        return [
            (row["memory_id"], unpack_vector(row["vector"]))
            for row in self._query(
                "SELECT memory_id, vector FROM memory_vectors WHERE model = ?",
                (model,),
            )
        ]

    def unvectorised(self, model: str, limit: int) -> list[Record]:
        """Memories with no vector for this model, oldest first.

        Everything written before embeddings were switched on lands here, which
        is what makes turning them on a backfill rather than a migration.
        """
        return [
            _record(row)
            for row in self._query(
                """
                SELECT m.* FROM memories m
                LEFT JOIN memory_vectors v
                    ON v.memory_id = m.id AND v.model = ?
                WHERE v.memory_id IS NULL
                ORDER BY m.id LIMIT ?
                """,
                (model, limit),
            )
        ]

    def memories_by_ids(self, ids: Sequence[int]) -> dict[int, Record]:
        """Fetch several memories at once, keyed by id.

        Returned as a mapping because the caller has already decided the order
        - a ranked list of ids - and a list here would invite re-sorting it by
        whatever the database felt like returning.
        """
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        return {
            row["id"]: _record(row)
            for row in self._query(
                f"SELECT * FROM memories WHERE id IN ({placeholders})", tuple(ids)
            )
        }

    def clear_vectors(self) -> int:
        """Drop every vector. Used when the embedding model changes."""
        with self._write() as connection:
            return connection.execute("DELETE FROM memory_vectors").rowcount

    def vector_models(self) -> list[str]:
        """Which models have vectors stored, for detecting a model change."""
        return [
            row["model"]
            for row in self._query("SELECT DISTINCT model FROM memory_vectors")
        ]

    def recent_memories(
        self, kind: Kind | None, limit: int, scope: Scope | None = None
    ) -> list[Record]:
        sql = "SELECT * FROM memories WHERE 1 = 1"
        params: list = []
        if kind is not None:
            sql += " AND kind = ?"
            params.append(kind.value)
        if scope is not None:
            sql += " AND (persona_id IS NULL OR persona_id IS ?)"
            params.append(scope.persona_id)
        sql += " ORDER BY importance DESC, updated_at DESC LIMIT ?"
        params.append(limit)
        return [_record(row) for row in self._query(sql, tuple(params))]

    def recent_summaries(
        self, since: datetime, exclude_source: str | None, limit: int
    ) -> list[Record]:
        """Conversation summaries written since `since`, newest first."""
        return [
            _record(row)
            for row in self._query(
                """
                SELECT * FROM memories
                WHERE kind = ? AND created_at >= ?
                  AND (? IS NULL OR source IS NULL OR source != ?)
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (
                    Kind.SUMMARY.value,
                    _bound(since),
                    exclude_source,
                    exclude_source,
                    limit,
                ),
            )
        ]

    def last_turn_at(self) -> datetime | None:
        """When anyone last said anything to Kai, in any conversation."""
        rows = self._query("SELECT MAX(created_at) AS at FROM turns")
        return _parse(rows[0]["at"]) if rows and rows[0]["at"] else None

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

    def active_conversation(
        self, day: str, *, new: bool = False, preferred_id: int | None = None
    ) -> int:
        """Claim or replace the shared pointer atomically across browser sessions."""
        with self._write() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT conversation_id FROM active_conversations WHERE day=?",
                (day,),
            ).fetchone()
            if row and not new:
                return int(row["conversation_id"])
            candidate = None
            if preferred_id is not None:
                candidate = connection.execute(
                    "SELECT id FROM conversations WHERE id=?",
                    (preferred_id,),
                ).fetchone()
            if candidate:
                conversation_id = int(candidate["id"])
            else:
                cursor = connection.execute(
                    "INSERT INTO conversations(title,started_at) "
                    "VALUES (?,?) RETURNING id",
                    (None, _now()),
                )
                conversation_id = int(cursor.fetchone()["id"])
            connection.execute(
                "INSERT INTO active_conversations(day,conversation_id,updated_at) "
                "VALUES (?,?,?) ON CONFLICT(day) DO UPDATE SET "
                "conversation_id=excluded.conversation_id, "
                "updated_at=excluded.updated_at",
                (day, conversation_id, _now()),
            )
            return conversation_id

    def current_active_conversation(self, day: str) -> int | None:
        rows = self._query(
            "SELECT conversation_id FROM active_conversations WHERE day=?", (day,)
        )
        return int(rows[0]["conversation_id"]) if rows else None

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

    def add_turn(
        self,
        conversation_id: int,
        role: str,
        content: str,
        persona_id: str | None = None,
        device_id: str | None = None,
    ) -> int:
        with self._write() as connection:
            cursor = connection.execute(
                """
                INSERT INTO turns
                    (conversation_id, role, content, created_at, persona_id, device_id)
                VALUES (?, ?, ?, ?, ?, ?) RETURNING id
                """,
                (conversation_id, role, content, _now(), persona_id, device_id),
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
                persona_id=_persona_of(row),
                device_id=row["device_id"],
            )
            for row in self._query(sql, tuple(params))
        ]

    def search_turns(
        self,
        query: str,
        limit: int,
        scope: Scope | None = None,
        exclude_conversation: int | None = None,
    ) -> list[Turn]:
        """Turns matching a full-text query, best match first.

        Ranked by `bm25` alone, unlike `search_memories` which breaks ties on
        importance. A turn has no importance and inventing one - recency, say -
        would quietly bury the answer to "what did I say about the eGPU in
        August", which is the question this exists for.
        """
        sql = """
                SELECT t.* FROM turns_fts f
                JOIN turns t ON t.id = f.rowid
                WHERE turns_fts MATCH ?
                  AND NOT EXISTS (SELECT 1 FROM forgotten_sources x
                    WHERE x.source = 'conversation:' || t.conversation_id)
        """
        params: list = [query]
        if scope is not None:
            sql += " AND (t.persona_id IS NULL OR t.persona_id IS ?)"
            params.append(scope.persona_id)
        if exclude_conversation is not None:
            sql += " AND t.conversation_id != ?"
            params.append(exclude_conversation)
        sql += " ORDER BY bm25(turns_fts) LIMIT ?"
        params.append(limit)
        return [
            Turn(
                id=row["id"],
                conversation_id=row["conversation_id"],
                role=row["role"],
                content=row["content"],
                created_at=_parse(row["created_at"]),
                persona_id=_persona_of(row),
            )
            for row in self._query(sql, tuple(params))
        ]

    def set_turn_vector(
        self, turn_id: int, model: str, vector: Sequence[float]
    ) -> None:
        with self._write() as connection:
            connection.execute(
                """INSERT INTO turn_vectors
                   (turn_id, model, dimensions, vector, created_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(turn_id) DO UPDATE SET model=excluded.model,
                   dimensions=excluded.dimensions, vector=excluded.vector,
                   created_at=excluded.created_at""",
                (turn_id, model, len(vector), pack_vector(vector), _now()),
            )

    def turn_vectors(self, model: str) -> list[tuple[int, tuple[float, ...]]]:
        return [
            (row["turn_id"], unpack_vector(row["vector"]))
            for row in self._query(
                "SELECT v.turn_id, v.vector FROM turn_vectors v "
                "JOIN turns t ON t.id = v.turn_id WHERE v.model = ? "
                "AND NOT EXISTS (SELECT 1 FROM forgotten_sources x WHERE "
                "x.source = 'conversation:' || t.conversation_id)",
                (model,),
            )
        ]

    def unvectorised_turns(
        self, model: str, limit: int, before: datetime | None = None
    ) -> list[Turn]:
        sql = """SELECT t.* FROM turns t LEFT JOIN turn_vectors v
                 ON v.turn_id=t.id AND v.model=? WHERE v.turn_id IS NULL
                 AND NOT EXISTS (SELECT 1 FROM forgotten_sources x WHERE
                   x.source = 'conversation:' || t.conversation_id)"""
        params: list = [model]
        if before is not None:
            sql += " AND t.created_at < ?"
            params.append(_bound(before))
        sql += " ORDER BY t.id LIMIT ?"
        params.append(limit)
        return [
            Turn(
                id=row["id"],
                conversation_id=row["conversation_id"],
                role=row["role"],
                content=row["content"],
                created_at=_parse(row["created_at"]),
                persona_id=_persona_of(row),
            )
            for row in self._query(sql, tuple(params))
        ]

    def turns_by_ids(self, ids: Sequence[int]) -> dict[int, Turn]:
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        rows = self._query(
            f"SELECT t.* FROM turns t WHERE t.id IN ({placeholders}) "
            "AND NOT EXISTS (SELECT 1 FROM forgotten_sources x WHERE "
            "x.source = 'conversation:' || t.conversation_id)",
            tuple(ids),
        )
        return {
            row["id"]: Turn(
                id=row["id"],
                conversation_id=row["conversation_id"],
                role=row["role"],
                content=row["content"],
                created_at=_parse(row["created_at"]),
                persona_id=_persona_of(row),
            )
            for row in rows
        }

    def turns_in(self, start: datetime, end: datetime) -> list[Turn]:
        """Every turn in a half-open window, across all conversations.

        Timestamps are written by `_now()` and are therefore always UTC in
        `isoformat()` spelling, which makes lexicographic order chronological
        order and lets SQLite compare them as the strings they are stored as.

        That holds for the stored side on its own. The bounds come from a
        caller and need not be UTC at all, so they go through `_bound()` first
        - see there for what comparing two different offsets as strings does.
        """
        return [
            Turn(
                id=row["id"],
                conversation_id=row["conversation_id"],
                role=row["role"],
                content=row["content"],
                created_at=_parse(row["created_at"]),
                persona_id=_persona_of(row),
            )
            for row in self._query(
                "SELECT t.* FROM turns t WHERE t.created_at >= ? AND t.created_at < ?"
                " AND NOT EXISTS (SELECT 1 FROM forgotten_sources x WHERE "
                "x.source = 'conversation:' || t.conversation_id)"
                " ORDER BY t.created_at, t.id",
                (_bound(start), _bound(end)),
            )
        ]

    def memories_in(self, start: datetime, end: datetime) -> list[Record]:
        """Memories written or touched in a window, by `updated_at`.

        `updated_at` rather than `created_at`, so a memory that already existed
        but came up again today counts as part of today. Storing an identical
        memory bumps that column precisely so this kind of question has an
        answer.
        """
        return [
            _record(row)
            for row in self._query(
                "SELECT * FROM memories WHERE updated_at >= ? AND updated_at < ?"
                " ORDER BY updated_at, id",
                (_bound(start), _bound(end)),
            )
        ]

    def list_conversations(self, limit: int) -> list[Conversation]:
        """Conversations, most recently active first.

        Ordered by the newest turn rather than by `started_at`, because "which
        conversation was I in" means the one that was last spoken in, not the
        one that happened to be opened first. A conversation with no turns
        sorts by when it was started, so a freshly opened one appears at the top
        where the person who just opened it expects it.
        """
        return [
            Conversation(
                id=row["id"],
                title=row["title"],
                started_at=_parse(row["started_at"]),
                turn_count=row["turn_count"],
            )
            for row in self._query(
                """
                SELECT c.*,
                       (SELECT COUNT(*) FROM turns t WHERE t.conversation_id = c.id)
                           AS turn_count,
                       COALESCE(
                           (SELECT MAX(t.created_at) FROM turns t
                            WHERE t.conversation_id = c.id),
                           c.started_at
                       ) AS last_active
                FROM conversations c
                ORDER BY last_active DESC, c.id DESC
                LIMIT ?
                """,
                (limit,),
            )
        ]

    def settled_conversations(self, before: datetime, limit: int) -> list[Conversation]:
        """Conversations that look finished and have never been distilled.

        "Finished" is inferred rather than declared: nothing in the API says a
        conversation is over, and asking the user to say so would be a button
        nobody presses. A conversation whose last turn is older than the cutoff
        is over in every sense that matters here - and if it turns out not to
        be, the worst case is that it gets distilled again later, which the
        unique index on `(kind, content)` collapses.

        The `NOT EXISTS` clause is what stops the same conversation being
        distilled every night forever. It looks for the summary specifically,
        not for any memory sourced here, so that a run which extracted memories
        and then failed before summarising is retried rather than abandoned
        half-done.

        Empty conversations never appear: the `JOIN` requires a turn, and there
        is nothing to distil out of silence.

        **A summary can belong to a conversation without naming it.** Two
        conversations that say the same thing get the same summary, and `store`
        collapses the second into the first, which keeps the first one's
        `source`. The second is recorded only as *evidence* on that summary. Until
        2026-09-28 this query looked only at `source`, so such a conversation
        stayed owed forever and was re-read on every pass. With
        `ORDER BY c.id LIMIT 3` in the daytime consolidation, three self-check
        probes ("Say the single word: ready.") would have taken every run.

        **A summary older than the last turn does not count** (Phase 6). With
        conversations distilled seconds after they go quiet, one that carries
        on afterwards has to be read again - before this, whatever was said
        after the first summary was never remembered at all.
        """
        return [
            Conversation(
                id=row["id"],
                title=row["title"],
                started_at=_parse(row["started_at"]),
                turn_count=row["turn_count"],
            )
            for row in self._query(
                """
                SELECT c.id, c.title, c.started_at, COUNT(t.id) AS turn_count
                FROM conversations c
                JOIN turns t ON t.conversation_id = c.id
                WHERE NOT EXISTS (
                    SELECT 1 FROM memories m
                    WHERE m.kind = ? AND m.source = 'conversation:' || c.id
                      AND m.updated_at >= (
                        SELECT MAX(t2.created_at) FROM turns t2
                        WHERE t2.conversation_id = c.id
                      )
                )
                AND NOT EXISTS (
                    SELECT 1 FROM memory_evidence e
                    JOIN memories m ON m.id = e.memory_id
                    WHERE m.kind = ? AND e.source = 'conversation:' || c.id
                      AND e.first_at >= (
                        SELECT MAX(t2.created_at) FROM turns t2
                        WHERE t2.conversation_id = c.id
                      )
                )
                -- Something distilled from it was forgotten: leave it be.
                AND NOT EXISTS (
                    SELECT 1 FROM forgotten_sources f
                    WHERE f.source = 'conversation:' || c.id
                )
                GROUP BY c.id
                HAVING MAX(t.created_at) < ?
                ORDER BY c.id
                LIMIT ?
                """,
                (Kind.SUMMARY.value, Kind.SUMMARY.value, _bound(before), limit),
            )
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
        # The column is guaranteed by `Store.__init__`, which adds it to any
        # table that predates it, so this needs no defensive lookup.
        confirmed_at=_parse(row["confirmed_at"]) if row["confirmed_at"] else None,
        evidence=row["evidence"],
        persona_id=_persona_of(row),
    )


def _persona_of(row: sqlite3.Row) -> str | None:
    """Tolerates a query that did not select the column (a join, a view)."""
    # .keys(), not `in row`: membership on a sqlite3.Row tests its values.
    return row["persona_id"] if "persona_id" in row.keys() else None  # noqa: SIM118
