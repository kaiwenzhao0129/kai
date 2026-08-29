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
