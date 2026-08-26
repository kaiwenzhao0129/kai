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
        description="conversation",
    ),
    TaskKind.REASONING: Rule(
        requires=("completion",),
        prefers=("thinking", "reason", "gpt-oss", "qwq"),
        avoids=("embed",),
        description="reasoning the caller marked as worth a stronger model",
    ),
    TaskKind.CODING: Rule(
        requires=("completion",),
        prefers=("coder", "code", "devstral", "starcoder"),
        avoids=("embed",),
        description="code",
    ),
    TaskKind.CLASSIFICATION: Rule(
        requires=("completion",),
        prefers=("mini", "small"),
        avoids=("embed",),
        prefer_small=True,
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


def preference_index(name: str, rule: Rule) -> int:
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
    return len(rule.prefers)
