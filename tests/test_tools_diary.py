"""Kai reading Kai's own diary.

Found by asking, on the live deployment: "what did we talk about in the diary?"
answered *"I don't have access to a diary or any previous conversation"* — true,
and it should not have been. The diary was written, rendered at `/diary`, and
reachable by a phone; the one participant who could not reach it was Kai.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from kai.diary import Diary, Source
from kai.errors import ToolInputError
from kai.tools.base import Permission
from kai.tools.builtin.diary import ReadDiary, diary_tools

VOICE = "You are Kai."
MODEL = "fake-model"


def write_day(diary: Diary, day: date, title: str, body: str) -> None:
    diary.write(
        day,
        sources=lambda start, end: [
            Source(
                at=datetime(day.year, day.month, day.day, 9, 30, tzinfo=UTC),
                kind="turn",
                who="user",
                text="something happened",
            )
        ],
        writer=lambda system, prompt: f"TITLE: {title}\nMOOD: settled\n\n{body}",
        voice=VOICE,
        model=MODEL,
    )


@pytest.fixture
def filled(diary: Diary) -> Diary:
    write_day(diary, date(2026, 8, 4), "A quiet Tuesday", "We sorted the disks.")
    write_day(diary, date(2026, 8, 5), "Ollama arrives", "The GPU earned its keep.")
    return diary


def test_it_is_a_read(filled: Diary) -> None:
    """It reads rows Kai wrote itself and creates nothing, so it needs no
    confirmation and can run inside the agent loop."""
    assert ReadDiary.permission is Permission.READ


def test_recent_entries_come_back_newest_first(filled: Diary) -> None:
    result = ReadDiary(filled).run({})

    assert result.ok
    assert "Ollama arrives" in result.output
    assert "A quiet Tuesday" in result.output
    assert result.data["dates"] == ["2026-08-05", "2026-08-04"]


def test_one_day_can_be_asked_for(filled: Diary) -> None:
    result = ReadDiary(filled).run({"date": "2026-08-04"})

    assert "We sorted the disks." in result.output
    assert "Ollama arrives" not in result.output
    assert result.data == {
        "date": "2026-08-04",
        "found": True,
        "title": "A quiet Tuesday",
    }


def test_a_day_with_nothing_written_says_so_specifically(filled: Diary) -> None:
    """Absence is an answer, and a different one from "there is no diary".

    Left to guess, the model says it has no diary at all - which is the sentence
    that prompted this whole tool.
    """
    result = ReadDiary(filled).run({"date": "2026-08-06"})

    assert result.ok
    assert result.data["found"] is False
    assert "no diary entry for 2026-08-06" in result.output
    assert "The diary exists" in result.output


def test_an_empty_diary_says_that_too(diary: Diary) -> None:
    result = ReadDiary(diary).run({})

    assert result.ok
    assert result.data == {"count": 0}
    assert "empty" in result.output


def test_a_bad_date_is_refused_with_the_shape(filled: Diary) -> None:
    with pytest.raises(ToolInputError, match="YYYY-MM-DD"):
        ReadDiary(filled).run({"date": "last tuesday"})


def test_the_limit_is_bounded(filled: Diary) -> None:
    """A model asking for a thousand entries must not be able to fill the
    window with them."""
    from kai.tools.builtin.diary import MAX_LIMIT

    assert len(ReadDiary(filled).run({"limit": 1}).data["dates"]) == 1
    assert ReadDiary(filled).run({"limit": 10_000}).data["count"] <= MAX_LIMIT
    assert ReadDiary(filled).run({"limit": 0}).data["count"] >= 1


def test_a_long_entry_is_trimmed(diary: Diary) -> None:
    """Entries are capped at 400 words when written, so this trims only the
    longest - and a tool that can quietly fill a context window because
    somebody asked about a busy fortnight is a tool with a hole in it."""
    from kai.tools.builtin.diary import BODY_CHARS

    write_day(diary, date(2026, 8, 4), "Long", "word " * 2000)
    result = ReadDiary(diary).run({"date": "2026-08-04"})

    assert len(result.output) < BODY_CHARS + 200
    assert result.output.endswith("...")


def test_no_diary_registers_no_tool() -> None:
    """Like `vision_tools`: a tool that always answers "not configured" is
    noise in a registry that only offers twelve of them to a prompt."""
    assert diary_tools(None) == ()


def test_a_diary_registers_one(filled: Diary) -> None:
    tools = diary_tools(filled)
    assert len(tools) == 1
    assert tools[0].name == "read_diary"
