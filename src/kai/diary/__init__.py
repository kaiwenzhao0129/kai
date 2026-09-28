"""Diary - the day, as Kai tells it.

**This module must not contain** AI reasoning, memory logic, or user
interaction. It decides *which* day, *what material* goes in front of the
model and *what shape* the result is stored in; it never decides what the day
meant. The writer is injected, exactly as memory injects its summariser, which
is what lets this be tested with `lambda system, prompt: "..."` and no model.

The one rule that is not stylistic: **entries are never read back into a
prompt.** They are generated, stored and served. A diary is the only prose in
Kai that nothing verifies, so treating it as a source of fact would let a small
embellishment become tomorrow's premise, in the one store that is read for
pleasure rather than audited. `Diary` therefore has no recall method and no
search - not as an omission, but because adding one is the way this feature
turns into a liability.

Specification: `specs/10-diary.md`
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from datetime import date, datetime, time, timedelta
from pathlib import Path

from kai.config import Config
from kai.diary.models import Entry, Source
from kai.diary.prompt import material, parse, rules
from kai.diary.store import Store
from kai.logging import get_logger

__all__ = [
    "Diary",
    "Entry",
    "Source",
    "Sources",
    "Writer",
    "NAME",
    "SPEC",
]

NAME = "diary"
SPEC = "specs/10-diary.md"

log = get_logger(__name__)

Sources = Callable[[datetime, datetime], Sequence[Source]]
"""Everything that happened in a half-open window `[start, end)`.

Supplied by the caller. The backend wires memory in; the diary never imports
it, and so never learns that turns and memories are different tables."""

Writer = Callable[[str, str], str]
"""`(system, prompt) -> text`. The model call, injected for the same reason."""

CATCH_UP_DAYS = 7
"""How far back a restart looks for days it owes an entry.

A week, because the host sleeps and the backend restarts, and an entry written
three days late from the same record is the same entry. Beyond that the
material has usually aged out of anything worth reconstructing, and a machine
returning from a fortnight off should not spend twenty generations catching
up before it answers anything."""


def _hash(voice: str) -> str:
    """A short, stable fingerprint of the personality that wrote an entry."""
    return hashlib.sha256(voice.encode("utf-8")).hexdigest()[:12]


class Diary:
    """Kai's diary. Owns its tables inside the memory database file."""

    def __init__(self, store: Store, *, max_words: int = 400) -> None:
        self._store = store
        self._max_words = max_words

    @classmethod
    def from_config(cls, config: Config) -> Diary:
        # Shares the memory database file on purpose; see store.py.
        return cls(Store(config.memory.path), max_words=config.diary.max_words)

    @classmethod
    def in_memory(cls, *, max_words: int = 400) -> Diary:
        return cls(Store(":memory:"), max_words=max_words)

    @property
    def path(self) -> Path:
        return self._store.path

    def close(self) -> None:
        self._store.close()

    # -- days -------------------------------------------------------------

    @staticmethod
    def window(day: date) -> tuple[datetime, datetime]:
        """The UTC instants a local calendar day starts and ends at.

        Local, because a diary is a human artifact and must agree with the day
        the user actually had - the entry for the 3rd should not begin with
        something said at five in the afternoon on the 2nd because that was
        midnight in UTC.

        Both ends are converted separately rather than by adding 24 hours, so
        the two days a year that are 23 or 25 hours long are still one day
        each.
        """
        start = datetime.combine(day, time.min).astimezone()
        end = datetime.combine(day + timedelta(days=1), time.min).astimezone()
        return start, end

    # -- writing ----------------------------------------------------------

    def write(
        self,
        day: date,
        *,
        sources: Sources,
        writer: Writer,
        voice: str,
        model: str,
    ) -> Entry | None:
        """Write the account of one day, replacing any existing one.

        Returns `None` for a day with nothing in it. That is the rule, not a
        failure: a silent day is honest, and an entry manufactured out of an
        empty record teaches exactly the habit the prompt spends its length
        forbidding. The gap in the page is itself true.
        """
        start, end = self.window(day)
        record = list(sources(start, end))
        if not record:
            log.info("no diary entry for %s: nothing happened", day)
            return None

        text = writer(
            voice + "\n\n" + rules(self._max_words),
            f"The record of {day:%A %d %B %Y}:\n\n{material(record)}",
        ).strip()
        if not text:
            raise ValueError(f"the writer returned nothing for {day}")

        title, mood, body = parse(text)
        if not body:
            raise ValueError(f"the writer returned no entry body for {day}")

        personas = sorted({s.persona for s in record if s.persona})
        entry_id = self._store.put(
            day, title, body, mood, model, _hash(voice), personas=personas
        )
        entry = self._store.get(day)
        assert entry is not None  # just written
        log.info(
            "diary entry #%s for %s: %d words from %d source(s)",
            entry_id,
            day,
            entry.words,
            len(record),
        )
        return entry

    def catch_up(
        self,
        *,
        sources: Sources,
        writer: Writer,
        voice: str,
        model: str,
        today: date | None = None,
        days: int = CATCH_UP_DAYS,
    ) -> list[Entry]:
        """Write any entry owed for a finished day, oldest first.

        Only finished days: today is still happening, and an entry about it
        would be an account of a morning presented as an account of a day.
        Missing a night is normal here - the host sleeps, the backend
        restarts - so this runs at startup as well as after the nightly wake.
        """
        today = today or date.today()
        first = today - timedelta(days=days)
        last = today - timedelta(days=1)
        if last < first:
            return []

        already = self._store.dates(first, last)
        owed = [
            first + timedelta(days=offset)
            for offset in range((last - first).days + 1)
            if first + timedelta(days=offset) not in already
        ]

        written: list[Entry] = []
        for day in owed:
            try:
                entry = self.write(
                    day, sources=sources, writer=writer, voice=voice, model=model
                )
            except Exception as exc:
                # One unwritable day must not stop the rest. The model being
                # down is the common case and it is temporary; the next run
                # will find the same day still owed.
                log.warning("could not write the diary for %s: %s", day, exc)
                continue
            if entry is not None:
                written.append(entry)
        return written

    # -- reading ----------------------------------------------------------

    def entry(self, day: date) -> Entry | None:
        return self._store.get(day)

    def entries(self, *, limit: int = 30, before: date | None = None) -> list[Entry]:
        """Newest first. `before` pages backwards through the archive."""
        return self._store.recent(max(1, limit), before)

    def delete(self, day: date) -> bool:
        """Forget a day. Reports whether there was one.

        There is no edit. An edited diary is not hers, and the only reason the
        artifact is worth reading is that it is an unsupervised account.
        Deleting one stays, because it is the user's disk and the user's days.
        """
        deleted = self._store.delete(day)
        if deleted:
            log.info("deleted the diary entry for %s", day)
        return deleted

    def count(self) -> int:
        return self._store.count()
