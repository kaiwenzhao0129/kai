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

from kai.backend.device import EMOTIONS, MOTIONS, MOVES, Device
from kai.personality.mood import Mood

MARKERS: Final[tuple[str, ...]] = tuple(f"<{name}>" for name in sorted(EMOTIONS))
"""Taken from the device's vocabulary rather than restated.

They are the VRM expression presets, and a second list here would be a second
thing to keep in step - which is the kind of drift that shows up as a mood the
avatar cannot render.
"""

LONGEST_MARKER: Final[int] = max(len(marker) for marker in MARKERS)

_HOLD: Final[int] = LONGEST_MARKER + 6
"""How much the stream holds back while it cannot yet tell. Longer than the
tidy marker, because the model's own spellings - `[concerned]:` or a bare
`Concerned` and the spaces after it - are longer."""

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

_NAMES = "|".join(sorted(EMOTIONS))
_NAMES_NOT_HAPPY = "|".join(sorted(EMOTIONS - {"happy"}))
_LEADING = re.compile(
    r"^[\s\"'\u201c]*(?:"  # an opening quote may come first
    rf"<\s*({_NAMES})\s*>"  # <relaxed>, the asked-for shape
    rf"|[\[(*]+\s*({_NAMES})\s*[\])*]+:?"  # [relaxed], (relaxed), **relaxed**
    rf"|({_NAMES})(?=[ \t]*:|[ \t]{{2,}}|[ \t]*\n|\.\s)[ \t]*[:.]?"  # bare word
    # "Relaxed You know what is wild?" - the word, one space, a capital. Not
    # for happy: "Happy Birthday" is an answer.
    rf"|({_NAMES_NOT_HAPPY})(?=[ \t](?-i:[A-Z]))"
    r")\s*",
    re.I,
)
"""The marker as asked for, and as the model sometimes writes it instead.

Live on 2026-09-29 a reply came back as "Relaxed  Just chatting then." - the
word without its brackets - and the next nine replies in that conversation
copied it, because each leaked word sat in the history as her own previous
turn. A bare word counts only with a colon, two spaces or a line break after
it, so "Happy to help" and "Excited about it?" are left alone."""


def _mood(match: re.Match[str]) -> str:
    return next(g for g in match.groups() if g).lower()


def split(text: str) -> tuple[str | None, str]:
    """Separate a leading mood marker from an answer.

    Returns `(None, text)` unchanged when there is no marker, which is the
    behaviour that matters: the model omitting one must cost the mood, never
    the answer.
    """
    match = _LEADING.match(text)
    if match is None:
        return None, text
    return _mood(match), text[match.end() :]


def emit_mood(marker: str, tracker: Mood, device: Device) -> dict[str, object]:
    """Apply a parsed mood to Kai's internal tracker and publish avatar state.

    `Device.update` is the event emitter: it derives the controller pose and
    wakes `/device` subscribers with the serializable Three.js payload. Keeping
    both writes here makes streaming and non-streaming chat use the same path.
    """
    emotion = marker.strip().lower()
    if emotion not in EMOTIONS:
        raise ValueError(f"unknown mood marker {marker!r}")
    felt = tracker.felt
    update = device.update
    felt(emotion)
    state = update(emotion=emotion)
    return state.as_dict()


MOTION_PREAMBLE: Final[str] = (
    "Your avatar has a body on Kaiwen's screen that really moves. When Kaiwen "
    "asks you to move, or you would naturally move, add one movement marker "
    "right after the mood marker: <sit> to sit down, <stand> to get up, <walk> "
    "to stroll to another spot, <closer> to come nearer, <back> to step away. "
    "Your hands move too: <wave>, <point>, <clap>, <heart> (a heart with both "
    "hands), <shrug>, <stretch>, <pickup> to pick something up and hold it, "
    "<putdown> to put it down, <drink> to sip from a cup, <feed> to eat an apple, "
    "and <hug> for a two-arm embrace. "
    "Asked to sit, use <sit>; asked to wave, use <wave>. Most replies have "
    "none. Never mention the marker, and do not say you cannot move. Use the "
    "marker, not an action between asterisks such as *sits down*."
)
"""Appended after `PREAMBLE` when the host turns movement on. Separate, so a
host without a body to move does not pay the tokens or invite the markers."""

_MOTION_NAMES = "|".join(MOTIONS)
_MOVE_NAMES = "|".join(MOVES)
_LONGEST_MOTION: Final[int] = max(len(name) for name in MOTIONS) + 2
_MOTION = re.compile(
    r"^\s*(?:"
    rf"<\s*({_MOTION_NAMES})\s*>"  # <sit>, <wave>: the asked-for shape
    # And the model's own spellings, which change from one run to the next:
    # "Sit. Alright", "sit:" and a bare "closer" with two spaces or a line
    # break after it (all seen 2026-09-30). Only for the five moves: a reply
    # opening "Point taken." or "Heart: ..." is words, not hands.
    rf"|({_MOVE_NAMES})(?=[ \t]*:|[ \t]{{2,}}|[ \t]*\n|\.\s)[ \t]*[:.]?"
    r")\s*",
    re.I,
)


def _motion(match: re.Match[str]) -> str:
    return (match.group(1) or match.group(2)).lower()


def _take_motions(text: str) -> tuple[str | None, str]:
    """Every movement marker at the start of `text`, and what follows. The last
    one wins: "stand, walk" is a walk."""
    motion: str | None = None
    match = _MOTION.match(text)
    while match is not None:
        motion, text = _motion(match), text[match.end() :]
        match = _MOTION.match(text)
    return motion, text


def _could_be_motion(candidate: str) -> bool:
    """Whether what has arrived so far may still turn into a movement marker."""
    lowered = candidate.lower()
    if len(lowered) > _LONGEST_MOTION + 2:
        return False
    if any(f"<{name}>".startswith(lowered) for name in MOTIONS):
        return True
    for name in MOVES:
        if name.startswith(lowered):
            return True
        # The whole word is here; one space, a colon or a full stop may yet
        # become two spaces, a line break, or a stop with a space after it.
        if lowered.startswith(name) and lowered[len(name) :] in (" ", ".", ":", "\t"):
            return True
    return False


def split_all(text: str) -> tuple[str | None, str | None, str]:
    """A leading mood marker and leading movement markers, in either order."""
    before, text = _take_motions(text)
    mood, text = split(text)
    after, text = _take_motions(text)
    return mood, after or before, text


class _MotionStage:
    """Removes the leading movement markers from a stream, if there are any."""

    __slots__ = ("_buffer", "_decided", "motion")

    def __init__(self) -> None:
        self._buffer = ""
        self._decided = False
        self.motion: str | None = None

    def feed(self, fragment: str) -> str:
        if self._decided or not fragment:
            return fragment
        found, rest = _take_motions(self._buffer + fragment)
        if found is not None:
            self.motion = found
        self._buffer = rest
        if not rest.strip() or _could_be_motion(rest.lstrip()):
            return ""  # nothing of the answer yet, or another marker on its way
        return self._release()

    def flush(self) -> str:
        found, self._buffer = _take_motions(self._buffer)
        if found is not None:
            self.motion = found
        return self._release()

    def _release(self) -> str:
        self._decided = True
        text, self._buffer = self._buffer, ""
        return text


_TAG = re.compile(r"([ \t]*)<\s*/?\s*([A-Za-z_]{1,15})\s*/?\s*>(?:[ \t]*:)?([ \t]*)")
_PARTIAL_TAG = re.compile(r"<\s*/?\s*[A-Za-z_]{0,15}\s*/?\s*")
_ASTERISKS = re.compile(r"\*([^*\n]{1,240})\*")
"""An action between asterisks. Long ones too: "*Picks up a cup of brown sugar
black tea latte and takes a slow, appreciative sip.*" is 83 characters."""
_ACTIONS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    (
        "back",
        re.compile(r"\b(steps? (back|away)|backs? (away|off|up)|pulls? away)\b", re.I),
    ),
    (
        "sit",
        re.compile(
            r"\b(sits?|sitting|sat|settles? (down|in|beside|next)|plops? down)\b", re.I
        ),
    ),
    ("stand", re.compile(r"\b(stands? up|gets? up|rises)\b", re.I)),
    # Her hands (2026-10-01). Putting down before picking up: "*puts down the
    # cup and picks up the book*" ends holding nothing new, and that is fine.
    (
        # "*Putsdown the object*": the space is optional (seen 2026-10-01).
        "putdown",
        re.compile(r"\b(puts?|sets?|places?|lays?) ?(it |that |the \w+ )?down\b", re.I),
    ),
    ("drink", re.compile(r"\b(sips?|sipping|drinks?|drinking|takes? a sip)\b", re.I)),
    ("pickup", re.compile(r"\b(picks? up|grabs?|lifts?|holds? up)\b", re.I)),
    ("wave", re.compile(r"\b(waves?|waving)\b", re.I)),
    ("point", re.compile(r"\b(points?|pointing)\b", re.I)),
    ("clap", re.compile(r"\b(claps?|clapping|applauds?)\b", re.I)),
    (
        "heart",
        re.compile(
            r"\b(heart (shape |sign )?with|makes? a heart|forms? a heart)\b", re.I
        ),
    ),
    ("shrug", re.compile(r"\b(shrugs?|shrugging)\b", re.I)),
    ("stretch", re.compile(r"\b(stretch(es)?|stretching)\b", re.I)),
    (
        "closer",
        re.compile(r"\b(closer|leans? in|steps? (toward|towards|forward|in))\b", re.I),
    ),
    ("walk", re.compile(r"\b(walks?|strolls?|paces?|wanders?)\b", re.I)),
)
"""First match wins, in this order: "*walks over and sits beside you*" sits."""


class _InlineStage:
    """The middle of a reply.

    Always: an action between asterisks moves her - the roleplay model wrote
    *settles down* when asked to sit (2026-09-30), and the everyday model
    *Picks up the cup* and *clap* when asked for hands (2026-10-01).

    For the roleplay model only (`loose`): any short tag goes - it wrote
    </neutral>, <wink>, </Assistant> and <br /> mid-reply - and a movement tag
    still moves her. Without `loose` tags pass untouched: a later <happy> in
    an everyday reply is content (`test_mood.py`)."""

    __slots__ = ("_buffer", "_loose", "_scanned", "_seen", "found", "motion")

    def __init__(self, *, loose: bool) -> None:
        self._buffer = ""
        self._loose = loose
        self._scanned = 0
        self._seen = ""
        self.motion: str | None = None
        self.found: list[str] = []  # every motion, in the order written

    def feed(self, text: str) -> str:
        if not self._loose:
            self._act(text)
            return text
        self._buffer += text
        cut = self._buffer.rfind("<")
        if (
            cut != -1
            and len(self._buffer) - cut <= 24
            and _PARTIAL_TAG.fullmatch(self._buffer, cut) is not None
        ):
            # Held with the spaces before it, so the tag and its spacing are
            # judged together once it closes.
            cut = len(self._buffer[:cut].rstrip(" \t"))
            ready, self._buffer = self._buffer[:cut], self._buffer[cut:]
        else:
            ready, self._buffer = self._buffer, ""
        return self._clean(ready)

    def flush(self) -> str:
        held, self._buffer = self._buffer, ""
        return self._clean(held)

    def _clean(self, text: str) -> str:
        out = _TAG.sub(self._tag, text)
        self._act(out)
        return out

    def _tag(self, match: re.Match[str]) -> str:
        name = match.group(2).lower()
        if name in MOTIONS:
            self.motion = self.motion or name
            self.found.append(name)
        # One space where the tag sat between words; none before a line break.
        spaced = match.group(1) or match.group(3)
        after = match.string[match.end() : match.end() + 1]
        return " " if spaced and after != "\n" else ""

    def _act(self, text: str) -> None:
        self._seen += text
        for match in _ASTERISKS.finditer(self._seen, self._scanned):
            self._scanned = match.end()
            name = next(
                (name for name, verb in _ACTIONS if verb.search(match.group(1))),
                None,
            )
            if name is not None:
                self.motion = self.motion or name
                self.found.append(name)


class Stripper:
    """Removes the markers from a stream of fragments: the leading mood and a
    movement marker before or after it - and with `loose`, for the uncensored
    roleplay model, any tag left in the middle (see `_InlineStage`). `mood` and
    `motion` say what was found."""

    __slots__ = ("_after", "_before", "_inline", "_mood", "_started")

    def __init__(self, *, loose: bool = False) -> None:
        self._before = _MotionStage()
        self._mood = _MoodStage()
        self._after = _MotionStage()
        self._inline = _InlineStage(loose=loose)
        self._started = False

    @property
    def mood(self) -> str | None:
        return self._mood.mood

    @property
    def motion(self) -> str | None:
        return self._before.motion or self._after.motion or self._inline.motion

    @property
    def motions(self) -> list[str]:
        """Every motion found so far, in order, each once: a reply can sit her
        down *and* have her pick up the cup (2026-10-01)."""
        seen: list[str] = []
        for name in [self._before.motion, self._after.motion, *self._inline.found]:
            if name is not None and name not in seen:
                seen.append(name)
        return seen

    def feed(self, fragment: str) -> str:
        """Take a fragment, return what should be sent on. May return ``""``."""
        return self._start(
            self._inline.feed(
                self._after.feed(self._mood.feed(self._before.feed(fragment)))
            )
        )

    def flush(self) -> str:
        """Whatever is still held back, at the end of the stream."""
        out = self._after.feed(self._mood.feed(self._before.flush()))
        out += self._after.feed(self._mood.flush())
        out = self._inline.feed(out + self._after.flush())
        return self._start(out + self._inline.flush())

    def _start(self, text: str) -> str:
        # What was left after the markers often began with their spaces and a
        # line break, and the page showed an empty first line (2026-09-30).
        if self._started:
            return text
        text = text.lstrip()
        self._started = bool(text)
        return text


class _MoodStage:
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
            self.mood = _mood(match)
            if match.end() == len(self._buffer):
                # "[concerned]" may still be followed by ":" or more spaces;
                # nothing of the answer has arrived yet, so wait for it.
                return ""
            self._decided = True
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
        match = _LEADING.match(held)
        if match is not None:
            self.mood = _mood(match)
            return held[match.end() :]
        return held

    def _could_still_be_a_marker(self) -> bool:
        candidate = self._buffer.lstrip().lstrip("\"'\u201c")
        if len(candidate) > _HOLD:
            return False
        opened = candidate.lstrip("<[(* \t")
        word = opened.rstrip(">])*: \t").lower()
        if not word:
            return True
        if any(name != word and name.startswith(word) for name in EMOTIONS):
            # "relax" may still become "relaxed" - unless the text already
            # ran past it ("relax, " is an answer, not a half-written marker).
            return opened.lower() == word
        if word not in EMOTIONS:
            return False
        # The whole word is here; what follows decides. One space after a bare
        # word could still grow into two, a colon or a line break.
        tail = opened[len(word) :]
        return tail in ("", " ", "\t", ".") or (
            candidate[0] in "<[(*" and set(tail) <= set(">])*: \t")
        )
