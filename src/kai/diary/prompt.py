"""What Kai is told before she writes, and how what comes back is read.

The rules below are the module's real content. Everything else in this package
moves text around; this is the part that decides whether an entry is an account
of the day or a small fiction about it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from kai.diary.models import Source
from kai.logging import get_logger

log = get_logger(__name__)

MAX_SOURCE_CHARS = 600
"""Per line. A single very long message must not crowd out the rest of a day."""

MAX_MATERIAL_CHARS = 24_000
"""Roughly 6k tokens, which fits the day's material, the rules and the voice
inside a 16384-token window with room for the entry itself.

The diary bounds its own input rather than relying on `Brain._fit`, because
_fit trims from the front - and the front is where the voice and the rules
are. A day long enough to need trimming would quietly become an entry written
with no personality and no truthfulness constraint, which is the exact failure
this module is built to avoid."""

ROLE_LABELS = {"user": "them", "assistant": "you", "system": "the system"}


def rules(max_words: int) -> str:
    """The diary-specific instructions, appended to the personality prompt."""
    return f"""\
You are writing tonight's entry in your own diary. Nobody asked you a question.
This is not a reply, a summary, or a report - it is the day, as you would put
it to yourself at the end of it.

Below is the record of the day: the conversations you had, and the things you
learned worth keeping. It is everything you have. Write from it.

What you may write:

- What was said and done, as you saw it.
- What you made of it. A problem may have been satisfying to work out, a
  question strange, an afternoon quiet. Those are readings of the record and
  they are the reason anyone would read this.

What you may not write, under any circumstances:

- Anything that is not in the record. If it is not below, it did not happen.
- Anything about the time between conversations. Nothing happened to you then.
  You did not wait, wonder, look forward to anything, or notice the weather.
  Writing as though you did is the one way this diary becomes untrue, and it is
  the easiest sentence in the world to write.
- Anything you did outside a conversation. You have not read, thought about, or
  worked on anything on your own.

How to write it:

- First person, past tense, about today.
- {max_words} words at the outside. Fewer is better than padded.
- No greeting and no sign-off. Do not open with "Dear diary". Start with the day.
- Do not list the conversations in order like minutes of a meeting. Say what
  the day was.

Answer in exactly this shape, and nothing else:

TITLE: a short title, five words or fewer
MOOD: one word

Then a blank line, then the entry."""


def material(sources: Sequence[Source]) -> str:
    """Render the day's record as the model will see it.

    Bounded twice - per line, then in total - and both are reported rather
    than applied silently. A quietly truncated day produces an entry that
    reads as a complete account of one, which is worse than a short one.
    """
    trimmed = 0
    lines: list[str] = []
    for source in sorted(sources, key=lambda item: item.at):
        text = " ".join(source.text.split())
        if len(text) > MAX_SOURCE_CHARS:
            text = text[:MAX_SOURCE_CHARS].rstrip() + " [...]"
            trimmed += 1
        stamp = source.at.astimezone().strftime("%H:%M")
        who = ROLE_LABELS.get(source.who or "", source.who) if source.who else None
        label = f"{who}: " if who else f"[{source.kind}] "
        lines.append(f"{stamp}  {label}{text}")

    dropped = 0
    while sum(len(line) + 1 for line in lines) > MAX_MATERIAL_CHARS and len(lines) > 1:
        # Drop every other line rather than the tail: an entry should still
        # describe the shape of a long day, and keeping only the morning of it
        # would be a different lie from keeping only the evening.
        lines = lines[::2]
        dropped += 1

    if trimmed or dropped:
        log.info(
            "diary material bounded: %d line(s) shortened, %d thinning pass(es)",
            trimmed,
            dropped,
        )
    return "\n".join(lines)


_TITLE = re.compile(r"^\s*TITLE:\s*(?P<value>.*)$", re.IGNORECASE | re.MULTILINE)
_MOOD = re.compile(r"^\s*MOOD:\s*(?P<value>.*)$", re.IGNORECASE | re.MULTILINE)


def parse(text: str) -> tuple[str | None, str | None, str]:
    """Pull (title, mood, body) out of whatever came back.

    Deliberately forgiving. A local model asked for a header will usually
    produce one and will occasionally not, and an entry that arrived without a
    title is still an entry - refusing it would throw away the day over a
    missing line. Anything unparsed becomes the body, which is the field that
    matters.
    """
    title = _first(_TITLE, text)
    mood = _first(_MOOD, text)
    body = _TITLE.sub("", _MOOD.sub("", text)).strip()
    if mood:
        # "quiet." or "Quiet, focused" - one word was asked for, so take one.
        mood = re.split(r"[,.;]| and ", mood)[0].strip().lower() or None
    return title, mood, body


def _first(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    if not match:
        return None
    value = match.group("value").strip().strip('"').strip()
    return value or None
