"""The diary, with no model and no database file.

Everything the diary needs from the rest of Kai arrives as a callable, so the
whole module is testable with two lambdas. That is the point of the injection,
not a side effect of it.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

import pytest

from kai.diary import Diary, Source
from kai.diary.prompt import MAX_MATERIAL_CHARS, material, parse, rules

VOICE = "You are Kai."
MODEL = "fake-model"

REPLY = """TITLE: A quiet Tuesday
MOOD: settled

We spent the morning on the disk layout.

It turned out to be simpler than either of us expected."""


@pytest.fixture
def diary():
    book = Diary.in_memory()
    yield book
    book.close()


def one_source(when: datetime | None = None) -> list[Source]:
    return [
        Source(
            at=when or datetime(2026, 8, 4, 9, 30, tzinfo=UTC),
            kind="turn",
            who="user",
            text="what is on the 1.8 TB disk?",
        )
    ]


def writer_returning(text: str):
    """A `Writer` that records what it was told and answers with `text`."""
    seen: list[tuple[str, str]] = []

    def write(system: str, prompt: str) -> str:
        seen.append((system, prompt))
        return text

    write.seen = seen  # type: ignore[attr-defined]
    return write


def write_one(diary: Diary, day: date, sources=None, reply: str = REPLY):
    writer = writer_returning(reply)
    entry = diary.write(
        day,
        sources=lambda start, end: sources if sources is not None else one_source(),
        writer=writer,
        voice=VOICE,
        model=MODEL,
    )
    return entry, writer


# -- days ---------------------------------------------------------------------


def test_window_is_a_local_day_not_a_utc_one() -> None:
    start, end = Diary.window(date(2026, 8, 4))
    assert start.astimezone().date() == date(2026, 8, 4)
    assert start.astimezone().time() == time(0, 0)
    # 23, 24 or 25 hours, depending on whether the clocks changed.
    assert timedelta(hours=23) <= end - start <= timedelta(hours=25)


def test_window_ends_where_the_next_one_begins() -> None:
    _, end = Diary.window(date(2026, 8, 4))
    next_start, _ = Diary.window(date(2026, 8, 5))
    assert end == next_start


# -- writing ------------------------------------------------------------------


def test_an_empty_day_gets_no_entry(diary: Diary) -> None:
    """A silent day is honest. The gap in the page is itself true."""
    entry, writer = write_one(diary, date(2026, 8, 4), sources=[])
    assert entry is None
    assert diary.count() == 0
    assert writer.seen == []  # the model was never even asked


def test_write_parses_title_mood_and_body(diary: Diary) -> None:
    entry, _ = write_one(diary, date(2026, 8, 4))
    assert entry is not None
    assert entry.title == "A quiet Tuesday"
    assert entry.mood == "settled"
    assert entry.body.startswith("We spent the morning")
    assert "TITLE:" not in entry.body
    assert entry.model == MODEL
    assert entry.entry_date == date(2026, 8, 4)


def test_the_voice_and_the_rules_both_reach_the_model(diary: Diary) -> None:
    _, writer = write_one(diary, date(2026, 8, 4))
    system, prompt = writer.seen[0]
    assert VOICE in system
    assert "not in the record" in system  # the truthfulness rule
    assert "1.8 TB disk" in prompt


def test_an_entry_records_which_personality_wrote_it(diary: Diary) -> None:
    entry, _ = write_one(diary, date(2026, 8, 4))
    assert entry is not None
    other = diary.write(
        date(2026, 8, 5),
        sources=lambda start, end: one_source(),
        writer=writer_returning(REPLY),
        voice="You are someone else entirely.",
        model=MODEL,
    )
    assert other is not None
    assert other.personality_hash != entry.personality_hash


def test_a_day_has_one_account_of_itself(diary: Diary) -> None:
    write_one(diary, date(2026, 8, 4))
    second, _ = write_one(diary, date(2026, 8, 4), reply="TITLE: Again\n\nRewritten.")
    assert second is not None
    assert second.body == "Rewritten."
    assert diary.count() == 1


def test_an_entry_without_a_header_is_still_an_entry(diary: Diary) -> None:
    entry, _ = write_one(diary, date(2026, 8, 4), reply="Just the prose, no header.")
    assert entry is not None
    assert entry.title is None
    assert entry.mood is None
    assert entry.body == "Just the prose, no header."


def test_a_writer_that_returns_nothing_is_an_error(diary: Diary) -> None:
    with pytest.raises(ValueError):
        write_one(diary, date(2026, 8, 4), reply="   ")


# -- the rule this module exists to hold --------------------------------------


def test_the_diary_cannot_be_read_back_into_a_prompt() -> None:
    """Guards the one constraint that is not a matter of taste.

    A `search` or `recall` on this class is how the diary stops being a record
    and starts being a source - so its absence is asserted rather than assumed.
    """
    for forbidden in ("search", "recall", "context_for", "index"):
        assert not hasattr(Diary, forbidden)


# -- reading ------------------------------------------------------------------


def test_entries_come_back_newest_first(diary: Diary) -> None:
    for day in (date(2026, 8, 2), date(2026, 8, 4), date(2026, 8, 3)):
        write_one(diary, day)
    assert [entry.entry_date.day for entry in diary.entries()] == [4, 3, 2]


def test_before_pages_backwards(diary: Diary) -> None:
    for day in (date(2026, 8, 2), date(2026, 8, 3), date(2026, 8, 4)):
        write_one(diary, day)
    older = diary.entries(before=date(2026, 8, 4))
    assert [entry.entry_date.day for entry in older] == [3, 2]


def test_delete_reports_whether_there_was_a_day(diary: Diary) -> None:
    write_one(diary, date(2026, 8, 4))
    assert diary.delete(date(2026, 8, 4)) is True
    assert diary.delete(date(2026, 8, 4)) is False
    assert diary.entry(date(2026, 8, 4)) is None


def test_there_is_no_way_to_edit_an_entry() -> None:
    """Deletion stays; editing never existed. An edited diary is not hers."""
    assert hasattr(Diary, "delete")
    for forbidden in ("edit", "update", "revise"):
        assert not hasattr(Diary, forbidden)


# -- catching up --------------------------------------------------------------


def test_catch_up_writes_owed_days_oldest_first(diary: Diary) -> None:
    today = date(2026, 8, 5)
    written = diary.catch_up(
        sources=lambda start, end: one_source(start),
        writer=writer_returning(REPLY),
        voice=VOICE,
        model=MODEL,
        today=today,
        days=3,
    )
    assert [entry.entry_date for entry in written] == [
        date(2026, 8, 2),
        date(2026, 8, 3),
        date(2026, 8, 4),
    ]


def test_catch_up_never_writes_today(diary: Diary) -> None:
    """Today is still happening; an account of a morning is not an account of
    a day."""
    today = date(2026, 8, 5)
    diary.catch_up(
        sources=lambda start, end: one_source(start),
        writer=writer_returning(REPLY),
        voice=VOICE,
        model=MODEL,
        today=today,
        days=3,
    )
    assert diary.entry(today) is None


def test_catch_up_leaves_days_that_already_have_an_entry(diary: Diary) -> None:
    write_one(diary, date(2026, 8, 4), reply="TITLE: Kept\n\nThe original.")
    written = diary.catch_up(
        sources=lambda start, end: one_source(start),
        writer=writer_returning(REPLY),
        voice=VOICE,
        model=MODEL,
        today=date(2026, 8, 5),
        days=3,
    )
    assert date(2026, 8, 4) not in [entry.entry_date for entry in written]
    kept = diary.entry(date(2026, 8, 4))
    assert kept is not None and kept.body == "The original."


def test_one_bad_day_does_not_stop_the_rest(diary: Diary) -> None:
    """The model being unreachable is the common failure and it is temporary."""

    def sometimes(system: str, prompt: str) -> str:
        if "3 August" in prompt:
            raise RuntimeError("the model is down")
        return REPLY

    written = diary.catch_up(
        sources=lambda start, end: one_source(start),
        writer=sometimes,
        voice=VOICE,
        model=MODEL,
        today=date(2026, 8, 5),
        days=3,
    )
    assert [entry.entry_date.day for entry in written] == [2, 4]


# -- the prompt ---------------------------------------------------------------


def test_rules_state_the_word_ceiling() -> None:
    assert "250 words" in rules(250)


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("TITLE: A\nMOOD: quiet\n\nBody.", ("A", "quiet", "Body.")),
        ("title: a\nmood: Quiet, focused\n\nBody.", ("a", "quiet", "Body.")),
        ('TITLE: "Quoted"\n\nBody.', ("Quoted", None, "Body.")),
        ("Body only.", (None, None, "Body only.")),
    ],
)
def test_parse_is_forgiving(reply: str, expected: tuple) -> None:
    assert parse(reply) == expected


def test_material_is_chronological_and_labelled() -> None:
    rendered = material(
        [
            Source(
                datetime(2026, 8, 4, 12, tzinfo=UTC), "turn", "later", who="assistant"
            ),
            Source(datetime(2026, 8, 4, 9, tzinfo=UTC), "turn", "earlier", who="user"),
            Source(datetime(2026, 8, 4, 15, tzinfo=UTC), "decision", "chose ext4"),
        ]
    )
    lines = rendered.splitlines()
    assert "earlier" in lines[0] and "them:" in lines[0]
    assert "later" in lines[1] and "you:" in lines[1]
    assert "[decision]" in lines[2]


def test_a_very_long_day_is_bounded_but_still_spans_the_day() -> None:
    """Trimming keeps the shape of the day rather than one end of it."""
    sources = [
        Source(
            datetime(2026, 8, 4, 0, tzinfo=UTC) + timedelta(minutes=i),
            "turn",
            "x" * 500,
            who="user",
        )
        for i in range(400)
    ]
    rendered = material(sources)
    assert len(rendered) <= MAX_MATERIAL_CHARS
    lines = rendered.splitlines()
    assert len(lines) > 1
    assert lines[0].startswith("00:00") or lines[0][:2].isdigit()
