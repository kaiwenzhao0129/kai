"""Fitting a conversation into the model's context window.

A context window is a hard wall, and hitting it is not an error you get told
about. Ollama silently drops tokens from the front of an over-long prompt, and
the front is where the system prompt lives — so the failure mode is not a crash
but a Kai that quietly forgets its personality and everything memory recalled,
partway through a long conversation.

This module exists so that decision is Kai's rather than the server's. The
brain measures what it is about to send, and if it does not fit, drops the
*oldest* conversation turns and says so in the log. The system prompt and the
question being asked are never the things that go.

## Why an estimate rather than a count

Counting exactly means running the model's tokenizer, which means shipping one.
The brain is standard-library only by design (`docs/architecture.md`), and a
tokenizer is a large dependency to add for a number that only needs to be
approximately right in the safe direction.

So this estimates, deliberately high, and the brain leaves a reserve on top.
Over-estimating costs a few dropped turns that would have fitted.
Under-estimating costs the system prompt. Those are not symmetric.

Accuracy is checkable rather than assumed: Ollama reports `prompt_eval_count`,
the real token count, on every response. `Completion.prompt_tokens` carries it
back, and the brain logs estimate against actual, so drift shows up in a log
rather than in behaviour.

## What that check actually found

It worked, and the answer was that the estimate erred *low* — the one direction
the module exists to avoid. Sixteen measurements against qwen3:14b, taken during
an orchestrator run:

    guessed ~249 tokens, backend counted 659
    guessed ~405 tokens, backend counted 866
    guessed ~787 tokens, backend counted 1195

The gap was near-constant at 380-460 tokens regardless of prompt size, which is
the signature of a fixed block of content nobody was counting rather than a
wrong rate. It was the **tool schemas**: five tools serialise to ~415 tokens,
they are sent on every tool-enabled call, and `estimate_messages` never saw
them, because they travel beside the messages rather than inside one.

Counting them removes the bias. What is left is ±5% of ordinary tokenizer
noise, still landing under in ten of the sixteen — so `SAFETY_FACTOR` converts
"approximately right" into "reliably high", which is what the first paragraph
promises.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from kai.brain.messages import Message
from kai.logging import get_logger

log = get_logger(__name__)

WORD_TOKENS = 1.0
"""A run of letters costs about one token.

Characters are the wrong unit and that was the second bug here. A tokenizer
splits on *boundaries*, so `the` and `assistant` are one token each while the
character count differs by six. Counting words tracks what actually happens;
counting characters gets prose roughly right and everything else badly wrong."""

LONG_WORD_CHARS = 6
"""Above this, a word starts splitting into pieces, one extra per this many
characters. `configuration` is not one token however common it looks."""

DIGIT_TOKENS = 1.0
SYMBOL_TOKENS = 1.0
"""Digits and punctuation are close to one token each.

This is what a file listing is made of - `/srv/media/Some.Film.2019.1080p.mkv`
is mostly separators and numbers - and it is why the old estimate under-counted
a directory listing by nearly half. Measured at 1.91 characters per token
against qwen3:14b, where the estimator assumed 3.5."""

WHITESPACE_PER_TOKEN = 8.0
"""Spaces are mostly absorbed into the token beside them, but not entirely:
indented JSON carries enough of them to matter."""

NEWLINE_TOKENS = 1.0
"""A line break is its own token, unlike a space.

Worth its own constant because the content where it matters most is the content
that was already being under-counted: a thirty-line directory listing is thirty
newlines, and pricing them as ordinary whitespace left the raw estimate below
the real count with only the safety margin covering the difference."""

MESSAGE_OVERHEAD_TOKENS = 4
"""Every message costs more than its text. The chat template wraps each turn in
role markers and separators — a handful of tokens that are invisible in the
content but real in the window."""

REQUEST_OVERHEAD_TOKENS = 24
"""Fixed scaffolding every request carries, whatever is in it.

Measured at 17 tokens for a prompt containing the word "hi": the template's own
preamble and the generation prompt that follows the last message. A proportional
margin cannot cover a fixed cost, which is how a short tool-free call still came
in over its estimate after the schemas were accounted for."""

TOOL_OVERHEAD_TOKENS = 8
"""Per tool, on top of its serialised schema.

The template renders each function definition with its own scaffolding, and the
JSON we serialise here is not byte-for-byte what the server builds — it is the
same information, formatted differently. Eight tokens a tool covers the
difference in the safe direction."""

SAFETY_FACTOR = 1.10
"""Applied to the final total, so the estimate is reliably high rather than
merely close.

Not a fudge factor covering a bug — the bug was the uncounted tool schemas and
that is fixed. This covers what remains: tokenization is not a linear function
of character count, and measured against qwen3:14b the residual error was ±5%
in both directions. A margin that only *nearly* always holds is not a margin,
because the failure it prevents is silent."""

CJK_RANGES: tuple[tuple[int, int], ...] = (
    (0x3040, 0x30FF),  # hiragana, katakana
    (0x3400, 0x4DBF),  # CJK extension A
    (0x4E00, 0x9FFF),  # CJK unified ideographs
    (0xAC00, 0xD7AF),  # hangul syllables
    (0xF900, 0xFAFF),  # CJK compatibility ideographs
    (0xFF00, 0xFFEF),  # halfwidth and fullwidth forms
)
"""Kai's model is Qwen, chosen partly for Chinese (`specs/model-stack.md`), and
CJK does not tokenize anything like English: a character is roughly a token,
not a quarter of one. Counting a Chinese conversation at four characters per
token would under-estimate it by about four times — precisely the direction
that loses the system prompt."""


_WORDS = re.compile(r"[^\W\d_]+", re.UNICODE)


def _is_cjk(character: str) -> bool:
    codepoint = ord(character)
    return any(low <= codepoint <= high for low, high in CJK_RANGES)


def estimate_tokens(text: str) -> int:
    """Approximate the token cost of a string, erring high.

    Counts what a tokenizer actually splits on rather than dividing by a
    characters-per-token constant: word runs, long-word continuations, digits,
    symbols, CJK, and the whitespace that does not get absorbed.

    Fitted against qwen3:14b over prose, a file listing, indented JSON, Python
    source, log lines, Chinese, and a mixture of all of them. It over-estimates
    every one of those - by 1.0x on the densest and 1.67x on pure CJK - and
    under-estimates none, which is the property the module exists for.
    """
    if not text:
        return 0

    cjk = sum(1 for character in text if _is_cjk(character))
    newlines = text.count("\n")
    whitespace = sum(1 for character in text if character.isspace()) - newlines
    digits = sum(1 for character in text if character.isdigit())

    words = [word for word in _WORDS.findall(text) if not _is_cjk(word[0])]
    letters = sum(len(word) for word in words)
    continuations = sum((len(word) - 1) // LONG_WORD_CHARS for word in words)

    symbols = len(text) - letters - digits - whitespace - newlines - cjk

    return round(
        len(words) * WORD_TOKENS
        + continuations
        + digits * DIGIT_TOKENS
        + max(0, symbols) * SYMBOL_TOKENS
        + cjk
        + newlines * NEWLINE_TOKENS
        + whitespace / WHITESPACE_PER_TOKEN
    )


def estimate_tools(tools: Sequence[Mapping[str, Any]]) -> int:
    """Approximate what offering these tools costs.

    Tool definitions are the largest thing in a prompt that does not look like
    part of one: they arrive beside the messages, the chat template folds them
    in, and they are invisible to anything counting message content. Five
    built-in tools are ~415 tokens, which was most of a 660-token prompt that
    had been estimated at 249.
    """
    if not tools:
        return 0
    serialised = json.dumps(list(tools), separators=(",", ":"), default=str)
    return estimate_tokens(serialised) + TOOL_OVERHEAD_TOKENS * len(tools)


def estimate_messages(
    messages: Sequence[Message], tools: Sequence[Mapping[str, Any]] = ()
) -> int:
    """Approximate the token cost of a whole request, erring high.

    `tools` is part of the prompt even though it is not part of a message.
    Leaving it out is what made this under-count by two and a half times.
    """
    content = sum(
        estimate_tokens(message.content) + MESSAGE_OVERHEAD_TOKENS
        for message in messages
    )
    total = content + estimate_tools(tools) + REQUEST_OVERHEAD_TOKENS
    return round(total * SAFETY_FACTOR)


@dataclass(frozen=True, slots=True)
class Budget:
    """How much context there is, and how much of it is spoken for."""

    context_tokens: int
    """The model's window, as configured. Must match what the backend is told —
    a budget computed against a window the server does not have is fiction."""

    reserve_tokens: int
    """Held back for the answer. The window holds prompt *and* completion, so
    filling it with prompt leaves the model nowhere to reply."""

    @property
    def prompt_limit(self) -> int:
        """The most a prompt may estimate at. At least one token, always."""
        return max(1, self.context_tokens - self.reserve_tokens)

    def fits(
        self, messages: Sequence[Message], tools: Sequence[Mapping[str, Any]] = ()
    ) -> bool:
        return estimate_messages(messages, tools) <= self.prompt_limit

    def fit(
        self, messages: Sequence[Message], tools: Sequence[Mapping[str, Any]] = ()
    ) -> list[Message]:
        """Return the largest recent slice of `messages` that fits.

        `tools` are charged before a single turn is kept. Trimming to exactly
        the limit and *then* adding four hundred tokens of schemas would
        overflow the window by precisely the amount this is supposed to
        prevent.

        What is protected, in order: every system message, then the final
        message — the question actually being asked. Conversation turns between
        them are kept newest-first and the oldest are dropped.

        Returning the input unchanged is the overwhelmingly common case; a
        conversation only ever trims once it has grown large.
        """
        if not messages:
            return []
        if self.fits(messages, tools):
            return list(messages)

        # Everything below works in pre-margin tokens against a limit that has
        # had the margin and the tool cost taken out of it, rather than
        # re-applying the factor on every candidate turn.
        budget = (
            round(self.prompt_limit / SAFETY_FACTOR)
            - estimate_tools(tools)
            - REQUEST_OVERHEAD_TOKENS
        )

        kept_indices = {
            index for index, message in enumerate(messages) if message.role == "system"
        }
        kept_indices.add(len(messages) - 1)
        used = sum(
            estimate_tokens(messages[index].content) + MESSAGE_OVERHEAD_TOKENS
            for index in kept_indices
        )

        if used > budget:
            # The system prompt and the question alone overflow the window.
            # Trimming further would mean dropping one of them, and a Kai that
            # answers a truncated question is worse than one that is slow, so
            # send it and let the server decide. Loud, because the fix is
            # configuration: a larger KAI_BRAIN_CONTEXT or a shorter prompt.
            log.warning(
                "system prompt and question estimate at %d tokens, over the "
                "%d available once %d tokens of tool schemas are charged; "
                "sending anyway - the backend will truncate. Raise "
                "KAI_BRAIN_CONTEXT, shorten the personality, or offer fewer "
                "tools.",
                used,
                max(0, budget),
                estimate_tools(tools),
            )
            return [messages[index] for index in sorted(kept_indices)]

        # Newest first, so the turns nearest the question survive. Stopping at
        # the first turn that will not fit — rather than skipping it and
        # continuing to look for smaller ones — keeps the kept turns
        # contiguous. A conversation with holes punched in it reads to the
        # model as a sequence of non-sequiturs, which is worse than a shorter
        # one that follows.
        for index in range(len(messages) - 1, -1, -1):
            if index in kept_indices:
                continue
            cost = estimate_tokens(messages[index].content) + MESSAGE_OVERHEAD_TOKENS
            if used + cost > budget:
                break
            kept_indices.add(index)
            used += cost

        kept = [messages[index] for index in sorted(kept_indices)]
        log.info(
            "trimmed conversation to fit context: %d of %d messages, ~%d of %d tokens",
            len(kept),
            len(messages),
            used,
            budget,
        )
        return kept
