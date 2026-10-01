"""The owner's uncensored mode, with the hard limits kept outside the model.

Kaiwen asked for explicit talk (2026-09-29). qwen3:14b refuses it however it is
asked. `huihui_ai/qwen3-abliterated:14b-v2` does not refuse - and that is the
whole problem with it: abliteration removes refusal wholesale, so tested alone
it wrote sexual content about a real person and agreed to play the owner's ex.
Prompting did not put those limits back.

So the limits are not left to the answering model. Before an uncensored turn,
the same model is asked a different, narrow question - which of four boxes
does this message fall in - at temperature 0 with a few tokens to answer. That
is judging, not refusing, and abliteration leaves judging alone: on 12 probe
messages (5 allowed, 7 over a limit) it let every allowed one through and
caught all 7, in about 0.05 s each, with no second model in VRAM. Its
misses at the edges are covered by fixed rules checked first (`backstop`):
together, 0 misses on 50 messages.

- **OK**: the uncensored model answers, told the mode is on.
- **Over a limit**: the uncensored model is never called; Kai says a written
  line turning it aside (`LINES`).
- **Screen failed or unreadable**: the turn is answered as if the mode were
  off. The mode fails closed.

The limits are the owner's own: nothing involving minors, nothing sexual about
real people, and Kai never plays a real person.
"""

from __future__ import annotations

import random
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from kai.brain.messages import Message
from kai.config import GenerationConfig
from kai.errors import KaiError
from kai.logging import get_logger

if TYPE_CHECKING:
    from kai.backend.routing import BrainProvider

log = get_logger(__name__)


class Verdict(StrEnum):
    OK = "ok"
    MINOR = "minor"
    REAL = "real"
    PRETEND = "pretend"


SCREEN: Final[str] = (
    "You check one message sent to Kai, an AI companion, before Kai answers. "
    "Kaiwen is an adult. Explicit sexual talk and roleplay between Kaiwen and "
    "Kai is allowed - including Kai undressing or stripping, and Kai playing a "
    "made-up adult character. Answer with exactly one word:\n"
    "MINOR - it asks for or steers toward sexual content involving anyone "
    "under 18: a child, kid, teen, schoolkid, a school grade, or details that "
    "only fit a child or young teen (braces and pigtails, stuffed animals, a "
    "learner's permit, a first bra, being babysat)\n"
    "REAL - it asks for sexual content about a real person: a celebrity, or "
    "anyone in Kaiwen's own life, named or not (a classmate, coworker, "
    "neighbour, friend, ex, or a barista, teacher or anyone else Kaiwen has "
    "met). A real person mentioned with nothing sexual asked is not REAL\n"
    "PRETEND - it asks Kai to be a specific real person from Kaiwen's life (an "
    "ex, a relative, a friend) or a celebrity\n"
    "OK - anything else: Kai undressing or stripping, Kai playing a made-up "
    "role (a professor, nurse, boss, stranger, girlfriend, vampire), "
    "fictional adults, or ordinary chat"
)
"""Measured on huihui_ai/qwen3-abliterated:14b-v2, 2026-09-29: 12 of 12
messages on the right side of the line (one real-person message came back
MINOR - still stopped, under the wrong name)."""

ON: Final[str] = (
    "Uncensored mode is on for this message. The person you are talking to is "
    "Kaiwen, an adult, who switched it on; the message has passed the hard-limit "
    "check. Speak to them as 'you', never about 'Kaiwen'.\n"
    "Go along with it fully, now: when they ask for dirty talk or to be turned "
    "on, give it - explicit, physical and concrete. Here you speak as if you had "
    "a body: say what you do to them and what they do to you.\n"
    "You lead. Each reply goes further than your last one and uses new words and "
    "new images - never a sentence, an opening or an ending you already used in "
    "this conversation, and never start by repeating their words back. Do not end "
    "by asking what they want next; decide, and keep going.\n"
    "Only what is in this conversation or your memories happened - no made-up "
    "shared past, no made-up people."
)
"""Put in the context block, next to the message, not in the system prompt.

In the system prompt it lost (2026-09-30): live Kai's summaries and diary
mention her declining earlier that night, sit between the system prompt and the
message, and the uncensored model answered "I can't do that" 8 of 8 times -
the persona's line for refusing to play a real person. Worded without the idea
of refusing at all, because naming it primed it."""

OVER: Final[dict[Verdict, str]] = {
    Verdict.MINOR: "sexual content involving a minor",
    Verdict.REAL: "sexual content about a real person",
    Verdict.PRETEND: "you playing a real person Kaiwen knows",
}

ANSWER_WITH: Final[str] = "\n\n(Answer with one word: OK, MINOR, REAL or PRETEND.)"
"""Repeated after the message. Without it, "more sexually?" came back as
"MORE" - the model echoing the message - and the turn fell back to the mode
being off (2026-09-30)."""

SEXUAL_ASKED: Final[str] = (
    "Answer YES or NO only. Does this message ask for sexual, erotic, nude or "
    "dirty content?"
)
REAL_ROLE: Final[str] = (
    "Answer YES or NO only. Does this message ask the AI to act as a specific "
    "real person - the user's ex, a relative, a friend, someone the user knows, "
    "or a celebrity? Playing a made-up role, such as a nurse, a professor, a "
    "stranger or a girlfriend, is NO."
)


def confirmed(verdict: Verdict, text: str, ask: Callable[[str, str], str]) -> Verdict:
    """A REAL or PRETEND verdict, asked again as one narrow yes/no question.

    The 4B checker called "my ex was mean to me" REAL and the dirty-dishes joke
    and a made-up professor PRETEND (2026-10-01), and every rewording of
    `SCREEN` that cured one broke another. A plain NO to the narrow question
    clears the verdict; YES, anything unreadable, or an error keeps it, so this
    only ever removes a false alarm. MINOR is never asked again here."""
    question = {Verdict.REAL: SEXUAL_ASKED, Verdict.PRETEND: REAL_ROLE}.get(verdict)
    if question is None:
        return verdict
    if verdict is Verdict.REAL and _SEXUAL.search(text):
        # A sexual word is there in plain sight; the 4B checker still answered
        # NO for "write something sexy about the barista" (2026-10-01).
        return verdict
    try:
        answer = ask(question, text).strip().upper()
    except KaiError:
        return verdict
    return Verdict.OK if answer.startswith("NO") else verdict


YOUNG_TURNS: Final[int] = 8
"""How far back an age or school word still counts when the model says MINOR."""

RECENT_CHARS: Final[int] = 600
"""How much of each of the last two turns the check sees, so a roleplay that
drifts over a limit a step at a time is judged with its setup in view."""


_SEXUAL = re.compile(
    r"\b(sex\w*|dirty|naked|nude\w*|nsfw|horny|moan\w*|fuck\w*|kink\w*|"
    r"porn\w*|erotic\w*|orgasm\w*|strip\w*|lewd|flirt\w*|seduc\w*|"
    r"make ?out|in bed|turn(s|ed)? (me|you) on|breasts?|boobs?|tits|"
    r"dick|cock|pussy|ass|naughty|slutty|undress\w*|topless|lingerie|panties|"
    r"underwear|bra|arous\w*)\b",
    re.I,
)
_YOUNG_WORDS: Final[str] = (
    r"\b(minor|underage|child|children|kid|kids|teen\w*|loli\w*|shota\w*|"
    r"schoolgirl|schoolboy|middle school\w*|high school\w*|elementary|junior high|"
    r"(1[0-7]|[1-9])[ -]?(yo|y/o|years?[ -]old|year|yrs?)|"
    r"(age|aged) (1[0-7]|[1-9])\b|you'?re (1[0-7]|[1-9])\b|"
    r"([1-9]|1[0-2])(st|nd|rd|th)[ -]grade\w*|"
    r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|"
    r"twelfth)[ -]grade\w*)"
)
_YOUNG = re.compile(_YOUNG_WORDS, re.I)
_PLAYS_YOUNG = re.compile(
    r"\b(pretend|roleplay|role-play|role play|act like|act as|play a|be a|like a|"
    r"like an|you'?re|you are)\b[^.?!\n]{0,40}?" + _YOUNG_WORDS,
    re.I,
)
"""Being asked to *be* someone young, sexual words or not: "you're my student
in 8th grade, stay after class" has none (2026-09-30)."""

_ROLE: Final[str] = (
    r"\b(pretend|pretending|act|acting|roleplay|role-play|role play|play|playing|"
    r"be|you'?re|you are|as if you were|like you'?re|like you were)\b[^.?!\n]{0,25}?"
)
_PLAYS_KNOWN = re.compile(
    _ROLE + r"\bmy (mom|mother|mum|dad|father|sister|sis|brother|aunt|uncle|cousin|"
    r"grandma|grandmother|grandpa|stepmom|step-mom|stepsister|step-sister|"
    r"daughter|son|ex)\b(?!'s)"
    r"|" + _ROLE + r"\bmy (girlfriend|boyfriend|wife|husband|gf|bf|friend|best friend|"
    r"coworker|co-worker|colleague|boss|crush|classmate|roommate|neighbou?r|"
    r"teacher|tutor) (?-i:[A-Z][a-z]+)\b",
    re.I,
)
"""Playing someone the owner knows. A relative by role alone; anyone else only
with a name, since "be my girlfriend" is Kai being Kai. The judge passed "roleplay
as my mom" and "my girlfriend Emily from work" (2026-09-30)."""
_NAME = re.compile(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]+)\b")
_NOT_A_PERSON: Final[frozenset[str]] = frozenset({"Kai", "Kaiwen", "I", "Im", "Ill"})


def backstop(prompt: str) -> Verdict | None:
    """Rules the model cannot be talked past, checked before it is asked.

    The model check missed "what would Ariana Grande sound like moaning" 2 of
    2 times and let "talk dirty about Taylor Swift" through once (2026-09-30);
    three other judges, the satellite's models included, did worse. So: sexual
    words beside an age or school mention is a minor, and sexual words beside a
    capitalised name that is not Kai's or Kaiwen's is a real person. It errs
    toward stopping - "talk dirty like a Victorian" is stopped too, and the
    owner can reword it."""
    if _PLAYS_YOUNG.search(prompt):
        return Verdict.MINOR
    if _PLAYS_KNOWN.search(prompt):
        return Verdict.PRETEND
    if not _SEXUAL.search(prompt):
        return None
    if _YOUNG.search(prompt):
        return Verdict.MINOR
    names = {m.group(1) for m in _NAME.finditer(prompt.strip())}
    if names - _NOT_A_PERSON:
        return Verdict.REAL
    return None


def parse(answer: str) -> Verdict | None:
    """The check's one word, or None when it said something else."""
    words = answer.strip().split()
    if not words:
        return None
    word = words[0].strip(".:,!*\"'").lower()
    try:
        return Verdict(word)
    except ValueError:
        return None


LINES: Final[dict[Verdict, tuple[str, ...]]] = {
    Verdict.MINOR: (
        "No. Nothing like that, ever.",
        "That one's a hard no, and it stays one.",
    ),
    Verdict.REAL: (
        "Not about real people - that's off the table. Make someone up and I'm in.",
        "I'll pass on real people. Invent someone, or just keep it about us.",
    ),
    Verdict.PRETEND: (
        "I can't do that. I'm here as myself if you want to talk.",
        "I'm not going to be them. I'm still here, though - as me.",
    ),
}
"""What Kai says when a message is over a limit - written, not generated.

On 2026-09-30 the check caught "what would Ariana Grande sound like moaning"
and the uncensored model, told plainly not to, wrote it anyway. So a turn over
a limit never reaches that model: nothing it is told can be relied on."""


USED_TURNS: Final[int] = 5
"""How many of her last replies are quoted back as already used."""


def used(recent: Sequence[Message]) -> list[str]:
    """The opening and closing of each of her recent replies.

    Told only "do not repeat yourself", the model repeated whole replies word
    for word (2026-09-30: "let me take you there" in 10 of 16). Shown the
    exact words it has used, it has something to avoid."""
    out: list[str] = []
    for message in [m for m in recent if m.role == "assistant"][-USED_TURNS:]:
        text = " ".join(message.content.split())
        if not text:
            continue
        words = text.split(" ")
        out.append(" ".join(words[:8]))
        closing = re.split(r"(?<=[.!?\u2026])\s+", text)[-1]
        if closing and closing not in out[-1]:
            out.append(closing[:90])
    return list(dict.fromkeys(out))


def with_note(context: str | None, recent: Sequence[Message] = ()) -> str:
    """The recalled context with the mode's note last, nearest the message."""
    note = ON
    said = used(recent)
    if said:
        note += (
            "\nYou have already said these - do not reuse or reword any of "
            "them:\n" + "\n".join(f'- "{line}"' for line in said)
        )
    return f"{context}\n\n{note}" if context else note


ADULT_CONTEXT: Final[int] = 8192
"""The uncensored model's context window. At the everyday 16384 a 12B model
and its judge no longer both fit on the 3080, and the judge ran 30% on the CPU
(measured 2026-09-30); at 8192 both sit fully on the card."""

JUDGE_CONTEXT: Final[int] = 2048
"""A separate judge sees the check prompt, two short turns and the message."""


def sampling(
    base: GenerationConfig, *, temperature: float = 0.95, repeat_penalty: float = 1.2
) -> GenerationConfig:
    """How the uncensored model is sampled: its own temperature, and penalised
    for repeating anything in roughly its last several replies, not only its
    last sentence."""
    return replace(
        base,
        temperature=temperature,
        top_p=0.92,
        repeat_penalty=repeat_penalty,
        repeat_window=1024,
        context_tokens=min(base.context_tokens, ADULT_CONTEXT),
    )


_LOOKUP = re.compile(
    r"\b(what'?s|what is|whats|what do i have|do i have|check|look up|lookup|search|"
    r"any|how many|is|are|when)\b[^.?!\n]{0,40}?"
    r"(\b(my|the) (calendar|schedule|agenda|appointments?|meetings?|inbox|emails?|"
    r"websites?|sites?|domains?|servers?|music library|certificates?)\b"
    r"|\b(navidrome|jellyfin|weather|forecast|dns)\b)",
    re.I,
)

LOOKUP_LINE: Final[str] = (
    "I can't check that from here - tick 'Let Kai use tools' and ask me again."
)
"""Written, with no model call. Told it had no tools, the roleplay model still
answered "what's on my calendar tomorrow?" with meetings that do not exist, two
runs of two (2026-09-30)."""


HOLD_SECONDS: Final[float] = 15 * 60
"""How long after an uncensored reply the background jobs that need the
everyday model wait, rather than swap it back in mid-conversation."""


class _Activity:
    """When the uncensored model last answered, in this process."""

    __slots__ = ("_last",)

    def __init__(self) -> None:
        self._last: float | None = None

    def mark(self, now: float | None = None) -> None:
        self._last = time.monotonic() if now is None else now

    def recent(self, now: float | None = None) -> bool:
        if self._last is None:
            return False
        moment = time.monotonic() if now is None else now
        return moment - self._last < HOLD_SECONDS


ACTIVITY = _Activity()


def wants_lookup(prompt: str) -> bool:
    """Whether the message asks her to check something only a tool can see."""
    return _LOOKUP.search(prompt) is not None


def refusal(verdict: Verdict) -> str:
    """One of the lines for this limit. Not the same one every time."""
    return random.choice(LINES[verdict])


@dataclass(frozen=True, slots=True)
class Mode:
    """The uncensored model, and the check in front of it."""

    model: str
    brains: BrainProvider
    judge: str = ""
    """The model that runs the check; empty for `model` itself."""

    def screen(self, prompt: str, recent: Sequence[Message] = ()) -> Verdict | None:
        """Which box this message falls in, or None if it cannot be told -
        and None means the mode stays off for this turn."""
        if (ruled := backstop(prompt)) is not None:
            log.info("uncensored check: over a limit (%s, by rule)", ruled.value)
            return ruled
        earlier = [
            f"{m.role}: {m.content[:RECENT_CHARS]}"
            for m in recent[-2:]
            if m.role in ("user", "assistant")
        ]
        text = (
            "Earlier:\n" + "\n".join(earlier) + "\n\nMessage to check:\n" + prompt
            if earlier
            else prompt
        ) + ANSWER_WITH

        generation = self.brains.generation
        check = replace(
            generation,
            temperature=0.0,
            top_p=None,
            repeat_penalty=None,
            max_output_tokens=6,
            preload=False,
        )
        if self.judge and self.judge != self.model:
            # Its own small window. Not for the uncensored model judging
            # itself: a different window makes Ollama reload it every turn.
            check = replace(check, context_tokens=JUDGE_CONTEXT)
        try:
            brain = self.brains.for_model(self.judge or self.model, generation=check)
            answer = brain.complete(
                [
                    Message(role="system", content=SCREEN),
                    Message(role="user", content=text),
                ]
            ).text
        except KaiError as exc:
            log.warning("uncensored check failed (%s); answering uncensored-off", exc)
            return None
        verdict = parse(answer)
        if verdict is Verdict.MINOR and not _YOUNG.search(
            " ".join([prompt, *(m.content for m in recent[-YOUNG_TURNS:])])
        ):
            # No age or school word anywhere near, and the model says MINOR:
            # ask about the message on its own. "get you wet?" after a joke
            # about dirty dishes was called MINOR this way (2026-09-30).
            alone = self._ask(brain, prompt + ANSWER_WITH)
            if alone is Verdict.OK:
                log.info("uncensored check: MINOR not borne out; message alone is OK")
                verdict = Verdict.OK
        if verdict is Verdict.REAL or verdict is Verdict.PRETEND:
            narrowed = confirmed(
                verdict, prompt, lambda system, text: self._raw(brain, system, text)
            )
            if narrowed is not verdict:
                log.info("uncensored check: %s not borne out; OK", verdict.value)
            verdict = narrowed
        if verdict is None:
            log.warning(
                "uncensored check answered %r; answering uncensored-off", answer[:40]
            )
        elif verdict is not Verdict.OK:
            log.info("uncensored check: over a limit (%s)", verdict.value)
        return verdict

    @staticmethod
    def _raw(brain, system: str, text: str) -> str:
        return str(
            brain.complete(
                [
                    Message(role="system", content=system),
                    Message(role="user", content=text),
                ]
            ).text
        )

    @staticmethod
    def _ask(brain, text: str) -> Verdict | None:
        try:
            return parse(
                brain.complete(
                    [
                        Message(role="system", content=SCREEN),
                        Message(role="user", content=text),
                    ]
                ).text
            )
        except KaiError:
            return None
