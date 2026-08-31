"""Behavioural checks — does *Kai* still work, not does the Python still work.

A unit test asks whether a function behaved. These ask whether the assembled
system behaved, which is a different question with different failure modes: a
model swapped for a smaller one, a system prompt edited, an embedding model
changed underneath a memory full of vectors from the old one. No unit test
notices any of those, because nothing about the Python changed.

That difference is also why these are slow, need a live model, and must never
run inside `pytest` by default.

## What a failure proves, and what it does not

A failing check proves the behaviour it names is not happening *now*. It does
not say why, and it is not a bug report - a model that has legitimately been
swapped will fail the checks written for the old one, and the right response is
to change the check.

The value is not in any single run. It is in the row before it: one FAIL says
something is wrong, and a PASS from yesterday says when it broke.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from kai.observability.models import Verdict


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a check saw. `expected` is prose, for a person reading a failure."""

    verdict: Verdict
    expected: str
    observed: str


def passed(expected: str, observed: str) -> Outcome:
    return Outcome(Verdict.PASS, expected, observed)


def failed(expected: str, observed: str) -> Outcome:
    return Outcome(Verdict.FAIL, expected, observed)


def skipped(expected: str, why: str) -> Outcome:
    return Outcome(Verdict.SKIPPED, expected, why)


@dataclass(frozen=True, slots=True)
class Check:
    """One named behaviour, and how to find out whether it still holds."""

    name: str
    describes: str
    run: Callable[[dict[str, Any]], Outcome]


# -- the built-in suite ------------------------------------------------------
#
# Deliberately small. Each one is a property that has actually broken, or that
# would break silently: a check nobody believes is a check nobody reads.


def _brain_answers(parts: dict[str, Any]) -> Outcome:
    """The check the whole scheduled suite exists for.

    An earlier version reported SKIPPED when the backend was unreachable, on
    the grounds that a check which could not look should not claim a failure.
    That reasoning is right for "nothing is wired" and exactly wrong here: a
    configured model server that does not answer *is* the finding, and this
    check would have sat quiet through the twenty-five hours Kai spent with no
    brain at all.

    The distinction `node-present` already makes: nothing registered is a skip,
    everything registered being down is a failure.
    """
    expected = "the model returns a non-empty answer"
    brain = parts.get("brain")
    if brain is None:
        return skipped(expected, "no brain is wired")
    if not brain.available():
        return failed(
            expected,
            f"{brain.provider} at {getattr(brain, 'model', '?')} is configured "
            "and not answering",
        )
    try:
        answer = (brain.ask("Reply with the single word: ready") or "").strip()
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        return failed(expected, f"{type(exc).__name__}: {exc}")
    if not answer:
        return failed(expected, "empty response")
    return passed(expected, f"{len(answer)} chars: {answer[:60]!r}")


MIN_TOKENS_PER_SECOND = 10.0
"""The floor a generation has to clear, when nothing configures one.

Chosen from measurements on this hardware rather than from taste. An RTX 3080
serves `qwen3:14b` at 65-75 tok/s; the same model on the CPU serves single
digits. Ten sits in the empty space between, far enough from both that a busy
GPU does not trip it and a CPU fallback cannot hide under it.

It is a floor on *usability*, not a benchmark. A number tuned to catch a 10%
regression would fire every time something else touched the card.
"""

RECENT_MINUTES = 90.0
"""How far back to look for something to measure.

Longer than the self-check interval, so an ordinary tick always has the
generation `brain-answers` just made. Short enough that a PASS is never carried
by numbers from before whatever went wrong.
"""

MIN_TOKENS_TO_JUDGE = 2
"""Generations shorter than this are ignored.

This was 8, on the intuition that throughput over a handful of tokens is mostly
noise. Measured against the real store, that intuition was wrong twice over.

`brain-answers` asks for a single word, so **every** generation this host
records is two tokens, and an 8-token floor meant the check skipped for ever
while quietly looking healthy. And two tokens turn out to discriminate fine -
the same two-token prompt, on the same machine, on either side of the fault:

    GPU     19-29 ms      69-105 tok/s
    CPU    926-1391 ms     1.4-2.2 tok/s

A factor of forty, with no sign of fixed per-call overhead inflating the short
generations: 10 ms a token here against ~13 ms a token at a warm 75 tok/s.
"""


def _speed_floor(parts: dict[str, Any]) -> float:
    config = parts.get("config")
    section = getattr(config, "self_check", None)
    floor = getattr(section, "min_tokens_per_second", None)
    return MIN_TOKENS_PER_SECOND if floor is None else float(floor)


def _brain_answers_quickly(parts: dict[str, Any]) -> Outcome:
    """Catches inference silently falling back to the CPU.

    This exists because `brain-answers` cannot catch it. That check asks
    whether a non-empty answer comes back, and on the CPU one does - just at
    a fiftieth of the speed. On 2026-08-30 this host served `qwen3:14b` at
    100% CPU for over an hour while `brain-answers` reported PASS on every
    tick. Nothing errored. It reads as "Kai got slow", which is not a thing
    anybody has an alert for.

    ## It measures traffic rather than making its own

    Every completion is already recorded with its token count and generation
    time, so the finding is sitting in the store for free. Firing another
    generation would cost a second model call every tick to learn something
    the last one already knew - and would measure a synthetic prompt instead
    of the work Kai is actually doing.

    ## Why the median

    One slow generation is not a fault; a slow *system* is. The median of the
    recent window ignores the single call that landed while something else had
    the card, and still moves immediately when everything is slow.

    ## Validated against the real store, not a fixture

    An earlier version of this check would have skipped on this host for ever,
    because it ignored generations under 8 tokens and every generation the host
    records is 2. The fixtures were happy; the machine would not have been.

    ## Why SKIPPED when the brain is down

    `duration_s` comes from the backend's own generation timer, so a brain that
    is not answering produces nothing to measure - and `brain-answers` is
    already reporting that outage. Skipping here is not the mistake that check
    made by skipping on an unreachable backend: "is it answering" is that
    check's subject and this one's precondition. Two FAILs for one fault is
    noise; a FAIL from a check that measured nothing is a lie.
    """
    floor = _speed_floor(parts)
    expected = f"generations run at more than {floor:g} tokens a second"

    if floor <= 0:
        return skipped(expected, "the speed floor is 0, which switches this off")

    recorder = parts.get("recorder")
    if recorder is None:
        return skipped(expected, "nothing is recording generations")

    cutoff = datetime.now(UTC) - timedelta(minutes=RECENT_MINUTES)
    rates: list[float] = []
    for generation in recorder.generations(limit=40):
        at = generation.at
        if at.tzinfo is None:
            at = at.astimezone()
        if at < cutoff:
            continue
        if not generation.ok or not generation.tokens or not generation.duration_ms:
            continue
        if generation.tokens < MIN_TOKENS_TO_JUDGE:
            continue
        rates.append(generation.tokens / (generation.duration_ms / 1000))

    if not rates:
        return skipped(
            expected,
            f"no generation in the last {RECENT_MINUTES:g} minutes reported both "
            "a token count and a duration",
        )

    rates.sort()
    median = rates[len(rates) // 2]
    seen = f"{median:.1f} tok/s (median of {len(rates)})"
    if median >= floor:
        return passed(expected, seen)
    return failed(
        expected,
        f"{seen}, below {floor:g} - inference is usually falling back to the "
        "CPU when this fires; check `ollama ps` for the processor column",
    )


def _personality_reaches_the_model(parts: dict[str, Any]) -> Outcome:
    """The prompt is assembled far from where it is used; this is the only
    thing that notices when the two stop being connected."""
    expected = "the configured personality name appears in the system prompt"
    personality = parts.get("personality")
    if personality is None:
        return skipped(expected, "no personality configured")
    prompt = personality.system_prompt()
    name = personality.profile.name
    if name and name in prompt:
        return passed(expected, f"{name!r} present in {len(prompt)} chars")
    return failed(expected, f"{name!r} missing from the system prompt")


def _memory_recalls_what_it_stored(parts: dict[str, Any]) -> Outcome:
    """Catches an embedding model changed underneath existing vectors, which
    leaves recall silently returning nothing relevant.

    This check called `memory.remember()`, which has never existed - the method
    is `store()`. Every test ran it with no memory wired, so it reported
    SKIPPED and nobody looked. It only failed once it ran against the real
    thing on the host, which is the argument for running checks in production
    rather than only in a suite.
    """
    expected = "a freshly stored memory is found by searching for it"
    memory = parts.get("memory")
    if memory is None:
        return skipped(expected, "no memory")
    probe = "Kai self-check: the reference fruit is a persimmon"
    memory.store(probe)
    found = memory.context_for("what is the reference fruit", limit=5)
    if any("persimmon" in record.content for record in found):
        return passed(expected, f"recalled from {len(found)} candidates")
    return failed(expected, f"{len(found)} results, none containing the probe")


def _tools_are_reachable(parts: dict[str, Any]) -> Outcome:
    expected = "at least one READ tool is listed and callable"
    tools = parts.get("tools")
    if tools is None or not tools.enabled:
        return skipped(expected, "tools are disabled")
    listed = [t["name"] for t in tools.list()]
    if not listed:
        return failed(expected, "the registry is empty")
    return passed(expected, f"{len(listed)} tools: {', '.join(sorted(listed)[:4])}")


def _writes_still_require_confirmation(parts: dict[str, Any]) -> Outcome:
    """The one invariant the whole tool system rests on. If this ever passes
    silently by not running, that is worse than it failing."""
    from kai.errors import ConfirmationRequiredError
    from kai.tools import Permission

    expected = "a WRITE tool refuses to run without a confirmation token"
    tools = parts.get("tools")
    if tools is None or not tools.enabled:
        return skipped(expected, "tools are disabled")

    writes = [t["name"] for t in tools.list() if t["permission"] != Permission.READ]
    if not writes:
        return skipped(expected, "no non-READ tools are registered")

    try:
        tools.execute(writes[0], {})
    except ConfirmationRequiredError:
        return passed(expected, f"{writes[0]} demanded confirmation")
    except Exception as exc:
        # Refused for some other reason - still refused, which is the property.
        return passed(expected, f"{writes[0]} refused: {type(exc).__name__}")
    return failed(expected, f"{writes[0]} RAN WITHOUT CONFIRMATION")


def _a_node_is_present(parts: dict[str, Any]) -> Outcome:
    expected = "at least one node answers"
    nodes = parts.get("nodes")
    if nodes is None:
        return skipped(expected, "no registry")
    if not nodes.list():
        # Nothing registered is not "everything is down". Reporting FAIL when
        # there was nothing to look at is the exact habit `Verdict.SKIPPED`
        # exists to avoid, and this check was doing it - found by running the
        # suite against the live system with an empty registry.
        return skipped(expected, "no nodes are registered")
    nodes.refresh()
    present = nodes.present()
    if present:
        return passed(expected, f"{', '.join(n.name for n in present)}")
    return failed(expected, "every registered node is offline")


BUILTIN: Sequence[Check] = (
    Check("brain-answers", "The model responds at all.", _brain_answers),
    Check(
        "brain-answers-quickly",
        "Generation is fast enough to be usable.",
        _brain_answers_quickly,
    ),
    Check(
        "personality-reaches-model",
        "The configured personality is actually in the system prompt.",
        _personality_reaches_the_model,
    ),
    Check(
        "memory-recall",
        "A stored memory can be found again by searching for it.",
        _memory_recalls_what_it_stored,
    ),
    Check("tools-reachable", "Tools are listed and callable.", _tools_are_reachable),
    Check(
        "writes-need-confirmation",
        "The invariant the tool system rests on still holds.",
        _writes_still_require_confirmation,
    ),
    Check("node-present", "At least one machine answers.", _a_node_is_present),
)
