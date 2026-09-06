"""What each kind of task wants, as data rather than as branches.

Kept as a table because routing decisions are the sort of thing that gets
argued about and adjusted, and a table can be read, diffed and tested. A tree of
`if kind is ...` says the same thing in a form nobody can review.

Nothing here mentions a specific machine. Rules describe what a *model* must be
able to do; which machine happens to have such a model is the registry's
business, and hard-coding "coding goes to the gaming PC" would break the moment
that machine is off - which, per `docs/network.md`, is most of the time.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from kai.router.models import TaskKind


@dataclass(frozen=True, slots=True)
class Rule:
    """What a task of one kind needs, and what it would rather have."""

    requires: tuple[str, ...] = ()
    """Capabilities the model must report. A hard filter."""

    prefers: tuple[str, ...] = field(default_factory=tuple)
    """Name fragments, best first. A soft ranking, matched case-insensitively
    against the model name.

    Deliberately no parameter counts here. `4b` is a substring of `qwen3:14b`,
    so a fragment meant to find the small model finds the large one instead -
    which is exactly what it did the first time this was written. Size is
    reported as a number by the node; guessing it from the name is worse data
    badly parsed.
    """

    avoids: tuple[str, ...] = field(default_factory=tuple)
    """Name fragments that make a model a poor fit for this kind, though still
    better than nothing."""

    avoids_capabilities: tuple[str, ...] = field(default_factory=tuple)
    """Capabilities that mark a model as specialised elsewhere.

    A capability rather than a name fragment, because the name is not reliable
    and this codebase has already been bitten by that: `4b` is a substring of
    `qwen3:14b`. A vision model may be called `qwen2.5vl`, `llava` or
    `moondream`, and no set of fragments catches all three without catching
    something else.

    Soft, not a hard filter. A vision model *can* hold a conversation, and a
    deployment whose only completion model has vision should still get an
    answer - it should simply not get one in preference to a model built for
    talking.

    Added after this cost something real. On 2026-09-06 the live router chose
    `qwen2.5vl:7b` over `qwen3:14b` for ordinary chat, because the two tied on
    preference and the vision model reports a 128k context against 41k - so
    context, the tiebreak that stands in for "more capable", picked it. Loading
    it evicted the chat model from a 12 GB card, landed on the CPU at 100%, and
    took the Ollama container down with it.
    """

    prefer_small: bool = False
    """Rank a smaller model higher, by reported size. For work that is short,
    frequent, and does not need depth - where a big model is slower for no
    gain. The inverse is the default: given two models that both fit, the
    larger one is the better answer."""

    description: str = ""


RULES: dict[TaskKind, Rule] = {
    TaskKind.CHAT: Rule(
        requires=("completion",),
        avoids=("coder", "code", "embed"),
        avoids_capabilities=("vision",),
        description="conversation",
    ),
    TaskKind.REASONING: Rule(
        requires=("completion",),
        prefers=("thinking", "reason", "gpt-oss", "qwq"),
        avoids=("embed",),
        avoids_capabilities=("vision",),
        description="reasoning the caller marked as worth a stronger model",
    ),
    TaskKind.CODING: Rule(
        requires=("completion",),
        prefers=("coder", "code", "devstral", "starcoder"),
        avoids=("embed",),
        avoids_capabilities=("vision",),
        description="code",
    ),
    TaskKind.CLASSIFICATION: Rule(
        requires=("completion",),
        prefers=("mini", "small"),
        avoids=("embed",),
        prefer_small=True,
        avoids_capabilities=("vision",),
        description="short structured work that wants the smallest model that works",
    ),
    TaskKind.EMBEDDING: Rule(
        requires=("embedding",),
        description="turning text into vectors",
    ),
    TaskKind.VISION: Rule(
        requires=("vision",),
        description="looking at an image",
    ),
}


def rule_for(kind: TaskKind) -> Rule:
    return RULES[kind]


def preference_index(name: str, rule: Rule, capabilities: tuple[str, ...] = ()) -> int:
    """How well a model name matches what this kind of task wants.

    Lower is better. Preferred fragments score by position, so the first listed
    wins; anything unmatched sits between preferred and avoided, because a
    general model is a reasonable fallback for a coding question and an
    embedding model is not.
    """
    lowered = name.lower()
    for index, fragment in enumerate(rule.prefers):
        if fragment in lowered:
            return index
    if any(fragment in lowered for fragment in rule.avoids):
        return len(rule.prefers) + 1
    if any(capability in capabilities for capability in rule.avoids_capabilities):
        # Ranked with the avoided names rather than excluded: still usable when
        # it is all there is, never preferred when it is not.
        return len(rule.prefers) + 1
    return len(rule.prefers)
