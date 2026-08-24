"""What a diary entry is, and what one is made from.

Two shapes, and the split between them is the module boundary. `Source` is
what the diary is given; `Entry` is what it produces. Neither mentions the
memory module, which is why this package imports nothing from it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True, slots=True)
class Source:
    """One thing that is known to have happened, flattened.

    Turns and memories arrive here as the same shape on purpose. The diary
    does not care which table a line came from - it cares when it happened,
    who said it, and what it said. Keeping the distinction would mean the
    diary knowing memory's vocabulary, which is the coupling this avoids.

    `kind` is free text (`turn`, `fact`, `decision`, ...) and is shown to the
    model as a label, never branched on.
    """

    at: datetime
    kind: str
    text: str
    who: str | None = None
    """The role, for a turn. None for anything that nobody said."""


@dataclass(frozen=True, slots=True)
class Entry:
    """One day, as Kai tells it."""

    id: int
    entry_date: date
    title: str | None
    body: str
    mood: str | None
    model: str
    personality_hash: str
    created_at: datetime

    @property
    def words(self) -> int:
        return len(self.body.split())
