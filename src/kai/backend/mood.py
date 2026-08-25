"""Asking the model how it feels, and taking the answer back out again.

The device can show an emotion (`kai/backend/device.py`) but nothing was
setting one, so the only mood Kai ever had was whatever a human last POSTed.
The model is the only thing that knows whether an answer is an apology or good
news, so the model is asked.

## The format was measured, not chosen

The obvious instruction - "begin with `<mood>happy</mood>`" - scored **2 out of
8** against qwen3:14b on this host. The failures were the useful part: every
one of them still signalled a mood, just in its own spelling.

    <neutral> To find out what graphics card...
    <sad>That sounds really frustrating...
    <relaxed>Imagine sitting by a quiet lake...

Asked instead for the shape it already wanted to produce, the same model scored
**12 out of 12**. So the marker is `<happy>` rather than `<mood>happy</mood>`,
which is not a style preference: it is the difference between a feature that
works and one that half works, and it cost one measurement to find.

## The marker never reaches a client

Stripped on the way out, both for whole answers and mid-stream. A user who sees
`<neutral>` at the front of a reply is looking at a bug, and clients cannot be
relied on to strip something they were not written to expect - the desktop UI,
the phone, and anything reading `/chat` predate this entirely.

## Why not a second classification call

It would leave the answer path untouched, which is tempting. But it can only
run *after* the answer exists, and the whole point is a face that changes as
Kai starts speaking. An expression that arrives a beat late is worse than none:
it reads as a delayed reaction rather than a feeling.
"""

from __future__ import annotations

import re
from typing import Final

from kai.backend.device import EMOTIONS

MARKERS: Final[tuple[str, ...]] = tuple(f"<{name}>" for name in sorted(EMOTIONS))
"""Taken from the device's vocabulary rather than restated.

They are the VRM expression presets, and a second list here would be a second
thing to keep in step - which is the kind of drift that shows up as a mood the
avatar cannot render.
"""

LONGEST_MARKER: Final[int] = max(len(marker) for marker in MARKERS)

PREAMBLE: Final[str] = (
    "Start every reply with exactly one mood marker, then a space, then your "
    f"answer. The markers are: {' '.join(MARKERS)}\n"
    "Use nothing else as a marker, and never mention it."
)
"""Appended to the system prompt, the way the tool preamble is.

It sits in the backend rather than in the personality because it is a
convention for reading the model's output, not a statement about who Kai is.
The personality decides the voice; this decides the envelope.

Stable text, which matters more than it looks: it goes in front of the
conversation, and anything that varies there costs a full prompt evaluation
every turn (`Brain.build_messages`).
"""

_LEADING = re.compile(r"^\s*<(" + "|".join(sorted(EMOTIONS)) + r")>[ \t]*", re.I)


def split(text: str) -> tuple[str | None, str]:
    """Separate a leading mood marker from an answer.

    Returns `(None, text)` unchanged when there is no marker, which is the
    behaviour that matters: the model omitting one must cost the mood, never
    the answer.
    """
    match = _LEADING.match(text)
    if match is None:
        return None, text
    return match.group(1).lower(), text[match.end() :]


class Stripper:
    """Removes a leading mood marker from a stream of fragments.

    A marker is short and arrives first, so this holds fragments back only
    until it can tell - at most `LONGEST_MARKER` characters, which is eleven.
    Once it knows, it stops buffering entirely and passes everything through.

    The hard case is the model *not* sending a marker. Waiting for one that
    never comes would stall the stream forever, so the buffer is also released
    the moment it can no longer become a marker - "Sure, " is not a prefix of
    any of them, so it flushes on the first fragment.
    """

    __slots__ = ("_buffer", "_decided", "mood")

    def __init__(self) -> None:
        self._buffer = ""
        self._decided = False
        self.mood: str | None = None

    def feed(self, fragment: str) -> str:
        """Take a fragment, return what should be sent on. May return ``""``."""
        if self._decided:
            return fragment

        self._buffer += fragment

        match = _LEADING.match(self._buffer)
        if match is not None:
            self._decided = True
            self.mood = match.group(1).lower()
            rest = self._buffer[match.end() :]
            self._buffer = ""
            return rest

        if self._could_still_be_a_marker():
            return ""

        self._decided = True
        held, self._buffer = self._buffer, ""
        return held

    def flush(self) -> str:
        """Whatever is still held back, at the end of the stream.

        A stream that ends inside a partial marker - or that was only a marker
        and nothing else - must not silently swallow it.
        """
        self._decided = True
        held, self._buffer = self._buffer, ""
        return held

    def _could_still_be_a_marker(self) -> bool:
        candidate = self._buffer.lstrip()
        if len(candidate) > LONGEST_MARKER:
            return False
        lowered = candidate.lower()
        return any(marker.startswith(lowered) for marker in MARKERS)
