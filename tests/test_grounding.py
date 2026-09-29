"""The clock, the place, her diary and the pinned knowledge in every turn."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from kai.backend.context import DIARY_CHARS, ContextBuilder, Grounding
from kai.knowledge import Knowledge
from kai.knowledge.models import Kind

PDT = timezone(timedelta(hours=-7))
NOON = datetime(2026, 9, 29, 12, 5, tzinfo=PDT)


@dataclass
class _Entry:
    entry_date: date
    title: str | None
    body: str


class _Diary:
    def __init__(self, *entries: _Entry) -> None:
        self._entries = list(entries)

    def entries(self, *, limit: int = 30, before=None):
        return self._entries[:limit]


def test_the_clock_says_when_and_where() -> None:
    line = Grounding(location="San Diego, CA", now=lambda: NOON).clock()
    assert "29 September 2026" in line
    assert "in San Diego, CA." in line
    assert line.startswith("Right now: ")


def test_no_place_is_not_a_blank_place() -> None:
    assert " in " not in Grounding(now=lambda: NOON).clock()


def test_a_recent_diary_entry_is_brought_along_trimmed() -> None:
    body = "Kaiwen fixed the tattoo. " * 100
    diary = _Diary(_Entry(date(2026, 9, 28), "Colours", body))
    text = Grounding(diary=diary, now=lambda: NOON).recent_diary()
    assert "Colours - Kaiwen fixed the tattoo." in text
    assert text.endswith(" ...")
    assert len(text) < DIARY_CHARS + 60


def test_an_old_entry_is_not_on_her_mind() -> None:
    diary = _Diary(_Entry(date(2026, 9, 20), None, "Long ago."))
    assert Grounding(diary=diary, now=lambda: NOON).recent_diary() == ""
    assert Grounding(diary=_Diary(), now=lambda: NOON).recent_diary() == ""


def test_the_block_leads_with_the_clock_and_carries_the_diary() -> None:
    diary = _Diary(_Entry(date(2026, 9, 29), None, "A quiet morning."))
    grounding = Grounding(location="San Diego, CA", diary=diary, now=lambda: NOON)
    block, _, degraded = ContextBuilder(grounding=grounding).recall("hi")
    assert block.startswith("Right now: ")
    assert "A quiet morning." in block
    assert degraded == ()


def test_the_owner_is_known_without_being_named() -> None:
    knowledge = Knowledge.in_memory()
    knowledge.add("Kaiwen", Kind.PERSON, note="Owner. Studies at UCSD; built Kai.")
    grounding = Grounding(pinned=("Kaiwen",), now=lambda: NOON)
    block, _, _ = ContextBuilder(knowledge=knowledge, grounding=grounding).recall(
        "what should I cook tonight?"
    )
    assert "Studies at UCSD" in block
    # Named in the message too: said once, not twice.
    block, _, _ = ContextBuilder(knowledge=knowledge, grounding=grounding).recall(
        "what does Kaiwen like?"
    )
    assert block.count("Studies at UCSD") == 1
    assert block.count("Kaiwen (person)") == 1


def test_without_grounding_nothing_changes() -> None:
    assert ContextBuilder().recall("hi")[0] is None
