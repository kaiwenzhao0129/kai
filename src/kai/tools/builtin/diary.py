"""Kai's own diary, readable by Kai.

Found by asking. On the live deployment, "what did we talk about in the diary?"
got:

    I don't have access to a diary or any previous conversation.

Which was true, and should not have been. Module 10 has Kai write a short entry
about each finished day, `/diary` renders them, the diary cookie exists so a
phone can read them — and the one participant who could not reach any of it was
Kai. The same shape as every other gap this project keeps finding: built,
tested, documented, and wired to fewer places than the claim implies.

## Why it is READ

It reads rows Kai wrote itself. Nothing is created, edited or deleted — writing
the diary stays where it was, in the nightly pass, by `catch_up`. So this runs
inside the agent loop like any other read, and needs no confirmation.

## What it deliberately does not do

**It does not read conversations.** A transcript is a different thing from a
day Kai chose to write down, and the diary is already the summary — pulling
whole conversations back into a prompt is how a context window is spent badly
and how a passing remark from three weeks ago becomes load-bearing. `docs/memory.md`
owns that question; this tool does not answer it.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from kai.errors import ToolInputError
from kai.logging import get_logger
from kai.tools.base import Parameter, Permission, Result

log = get_logger(__name__)

DEFAULT_LIMIT = 5
MAX_LIMIT = 20
BODY_CHARS = 1500
"""Per entry. Entries are capped at 400 words when written, so this trims only
the longest of them, and trimming is better than a tool that can quietly fill a
context window because somebody asked about a busy fortnight."""


def _render(entry: Any) -> str:
    head = entry.entry_date.isoformat()
    if entry.title:
        head = f"{head} - {entry.title}"
    if entry.mood:
        head = f"{head} [{entry.mood}]"
    body = entry.body or ""
    if len(body) > BODY_CHARS:
        body = body[:BODY_CHARS] + "..."
    return f"{head}\n{body}"


class ReadDiary:
    """Read the entries Kai wrote about its own days."""

    name = "read_diary"
    description = (
        "Read Kai's own diary: the short entry Kai writes about each finished "
        "day. Use it when the user asks what happened on a day, what you wrote "
        "about it, or what you remember of a period. Give 'date' as YYYY-MM-DD "
        "for one day, or leave it out for the most recent entries."
    )
    permission = Permission.READ
    parameters = (
        Parameter(
            name="date",
            description="One day, as YYYY-MM-DD. Omit for the most recent entries.",
            required=False,
        ),
        Parameter(
            name="limit",
            description=(
                f"How many recent entries to return when no date is given. "
                f"Default {DEFAULT_LIMIT}, maximum {MAX_LIMIT}."
            ),
            required=False,
            type="integer",
        ),
    )

    def __init__(self, diary: Any) -> None:
        self._diary = diary

    def run(self, arguments: Mapping[str, Any]) -> Result:
        raw_date = arguments.get("date")
        if raw_date not in (None, ""):
            return self._one_day(str(raw_date).strip())
        return self._recent(arguments.get("limit"))

    def _one_day(self, raw: str) -> Result:
        try:
            day = date.fromisoformat(raw)
        except ValueError as exc:
            # The model gets told the shape rather than a stack trace, because
            # the useful next move is to try again with a real date.
            raise ToolInputError(f"{raw!r} is not a date; use YYYY-MM-DD") from exc

        entry = self._diary.entry(day)
        if entry is None:
            # Absence is an answer, and a specific one. "Nothing is written for
            # that day" is what the model should say; left to guess, it says
            # there is no diary at all, which is how this tool came to exist.
            return Result(
                tool=self.name,
                ok=True,
                output=(
                    f"There is no diary entry for {day.isoformat()}. The diary "
                    f"exists; nothing was written for that day."
                ),
                data={"date": day.isoformat(), "found": False},
            )
        log.info("read diary entry for %s", day)
        return Result(
            tool=self.name,
            ok=True,
            output=_render(entry),
            data={"date": day.isoformat(), "found": True, "title": entry.title},
        )

    def _recent(self, raw_limit: Any) -> Result:
        limit = DEFAULT_LIMIT
        if raw_limit not in (None, ""):
            try:
                limit = int(raw_limit)
            except (TypeError, ValueError) as exc:
                raise ToolInputError(f"{raw_limit!r} is not a number") from exc
        limit = max(1, min(limit, MAX_LIMIT))

        entries = self._diary.entries(limit=limit)
        if not entries:
            return Result(
                tool=self.name,
                ok=True,
                output=(
                    "The diary is empty. Kai writes one entry per finished day, "
                    "so there is nothing here yet."
                ),
                data={"count": 0},
            )
        log.info("read %d diary entries", len(entries))
        return Result(
            tool=self.name,
            ok=True,
            output="\n\n".join(_render(entry) for entry in entries),
            data={
                "count": len(entries),
                "dates": [entry.entry_date.isoformat() for entry in entries],
            },
        )


def diary_tools(diary: Any) -> tuple:
    """The diary tool, when there is a diary.

    Registered separately, like `vision_tools`, because a deployment can run
    without one - and a `read_diary` that always answers "no diary is
    configured" is noise in a registry that only offers twelve tools to a
    prompt.
    """
    if diary is None:
        return ()
    return (ReadDiary(diary),)
