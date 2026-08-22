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
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from kai.brain.messages import Message
from kai.logging import get_logger

log = get_logger(__name__)

CHARS_PER_TOKEN = 3.5
"""For alphabetic text. The usual rule of thumb is 4; this is deliberately
lower so the estimate errs high, for the reason given in the module docstring."""

MESSAGE_OVERHEAD_TOKENS = 4
"""Every message costs more than its text. The chat template wraps each turn in
role markers and separators — a handful of tokens that are invisible in the
content but real in the window."""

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


def _is_cjk(character: str) -> bool:
    codepoint = ord(character)
    return any(low <= codepoint <= high for low, high in CJK_RANGES)


def estimate_tokens(text: str) -> int:
    """Approximate the token cost of a string, erring high.

    Two scripts, two rates: CJK characters count as one token each, everything
    else at `CHARS_PER_TOKEN`. Mixed text is counted piecewise, which is the
    common case here — English prose containing a Chinese name.
    """
    if not text:
        return 0
    cjk = sum(1 for character in text if _is_cjk(character))
    return cjk + round((len(text) - cjk) / CHARS_PER_TOKEN)


def estimate_messages(messages: Sequence[Message]) -> int:
    """Approximate the token cost of a whole message list."""
    return sum(
        estimate_tokens(message.content) + MESSAGE_OVERHEAD_TOKENS
        for message in messages
    )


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

    def fits(self, messages: Sequence[Message]) -> bool:
        return estimate_messages(messages) <= self.prompt_limit

    def fit(self, messages: Sequence[Message]) -> list[Message]:
        """Return the largest recent slice of `messages` that fits.

        What is protected, in order: every system message, then the final
        message — the question actually being asked. Conversation turns between
        them are kept newest-first and the oldest are dropped.

        Returning the input unchanged is the overwhelmingly common case; a
        conversation only ever trims once it has grown large.
        """
        if not messages:
            return []
        if self.fits(messages):
            return list(messages)

        kept_indices = {
            index for index, message in enumerate(messages) if message.role == "system"
        }
        kept_indices.add(len(messages) - 1)
        used = sum(
            estimate_tokens(messages[index].content) + MESSAGE_OVERHEAD_TOKENS
            for index in kept_indices
        )

        if used > self.prompt_limit:
            # The system prompt and the question alone overflow the window.
            # Trimming further would mean dropping one of them, and a Kai that
            # answers a truncated question is worse than one that is slow, so
            # send it and let the server decide. Loud, because the fix is
            # configuration: a larger KAI_BRAIN_CONTEXT or a shorter prompt.
            log.warning(
                "system prompt and question estimate at %d tokens, over the "
                "%d-token prompt limit; sending anyway - the backend will "
                "truncate. Raise KAI_BRAIN_CONTEXT or shorten the personality.",
                used,
                self.prompt_limit,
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
            if used + cost > self.prompt_limit:
                break
            kept_indices.add(index)
            used += cost

        kept = [messages[index] for index in sorted(kept_indices)]
        log.info(
            "trimmed conversation to fit context: %d of %d messages, ~%d of %d tokens",
            len(kept),
            len(messages),
            used,
            self.prompt_limit,
        )
        return kept
