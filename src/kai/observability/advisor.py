"""Turning a finding into something a person can act on.

`specs/phase-4.md` §15. `critique.py` is §14 and produces the raw material:

    brain-answers failed 62 of the last 100 runs

That is a fact and it is not advice. §15 wants the sentence after it - *"I
noticed something"* - and that sentence needs the rest of the system in view:
which machines exist, which models they hold, what is turned off and why.

## Where this sits in the safety loop

§16 draws the loop and the line through it:

    detect -> analyse -> recommend -> explain -> ask Kaiwen -> approve
           -> backup -> sandbox -> test -> deploy -> monitor -> roll back

    Never:  Kai thinks something is better -> Kai changes itself

This file is **`analyse -> recommend -> explain`** and stops dead at *ask
Kaiwen*. There is no approve, no apply, and nothing here writes anything.
A recommendation is prose for a person to read.

## The three rules that keep it honest

This is the first thing in Kai that puts Kai's own findings into a model and
reads the answer back as though it meant something. A model asked "how could
this system be better" will happily invent a machine you do not own.

1. **Every recommendation must cite a finding.** No finding, no
   recommendation, and no model call at all. The advice is grounded in
   something measured rather than in the model's idea of a good setup.
2. **Anything that does not map back to a finding is dropped**, not guessed at
   - the same trade `memory._parse_memories` makes and for the same reason: a
   dropped line costs less than an invented one.
3. **The inventory is rendered by code, from what the system actually
   reports.** The model is given facts and asked for a judgement; it is never
   asked what the facts are.

## What cannot be recommended yet, and why it is not faked

§15's own example is *"your gaming PC has significantly more capacity, benchmark
a larger model there"*. **Nothing records VRAM capacity.** `Node` carries a
name, a runtime, a status, latency and the models a node reported - and a model
carries `size_bytes`, which is how big it is, not how much room there is.

So the advisor is told model sizes and node presence and is told, in the
prompt, that it does not know capacities. Producing that example sentence would
mean inventing a number about hardware, which is the exact failure this is most
likely to have and the one that would discredit everything else it says.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from kai.logging import get_logger
from kai.observability.critique import Finding

log = get_logger(__name__)

Advisor = Callable[[str], str]
"""Reads the briefing, returns JSON. Supplied by the caller.

Injected rather than imported for the reason `Memory.summarize` takes a
summariser: observability may not import the brain, and a function is the whole
of what is needed. It also means this is testable without a model.
"""

MAX_RECOMMENDATIONS: Final[int] = 8
"""A ceiling on how many survive. A page of advice is a page nobody reads, and
a model asked to comment on nine findings will comment on nine."""

BRIEFING: Final[str] = """\
You are looking at your own system and advising the person who runs it.

For each finding below, say what they should consider. Reply with JSON only, a
list of objects:

[{"for": "<the exact id given>", "recommendation": "<one or two sentences>"}]

Rules, and they matter more than being helpful:

- Only use an id that appears below. Anything else is discarded.
- Recommend at most one thing per finding, and skip a finding entirely if the
  honest answer is that there is nothing to do about it yet. An empty list is a
  perfectly good reply.
- Recommend only what a person could do with the machines and models listed.
  You do NOT know how much memory any machine has, or what hardware exists
  beyond what is listed. Never state a capacity, a speed or a price.
- Say what to consider and why, not what you will do. You are not going to do
  anything; this is read by a person who decides.
- No preamble, no apology, no restating the finding.

"""
"""The instructions, written as prohibitions where the failure is asymmetric.

"Never state a capacity" is the load-bearing one: the only way this becomes
worse than useless is by sounding authoritative about hardware nobody recorded.
"""


@dataclass(frozen=True, slots=True)
class Inventory:
    """What is true about the system, rendered by code from what it reports.

    Every field here comes from something that answered - a node that replied to
    a probe, a config that was loaded. Nothing is inferred, and nothing the
    model says can get into this object.
    """

    model: str
    provider: str
    nodes: tuple[str, ...] = ()
    models: tuple[str, ...] = ()
    tools_enabled: bool = True
    vision_model: str = ""

    def as_briefing(self) -> str:
        lines = [f"Your model: {self.model} via {self.provider}."]
        lines.append(
            "Machines: " + (", ".join(self.nodes) if self.nodes else "only this one")
        )
        if self.models:
            lines.append("Models reported by those machines: " + ", ".join(self.models))
        lines.append(f"Tools: {'on' if self.tools_enabled else 'off'}.")
        lines.append(
            f"Vision: {self.vision_model}."
            if self.vision_model
            else "Vision: off - no model is configured."
        )
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Recommendation:
    """One thing to consider, and the measurement it came from."""

    concern: str
    subject: str
    recommendation: str
    """Written by the model, for a person."""

    because: str
    """The finding, verbatim. Carried so the advice can never be read without
    the measurement that produced it - a recommendation on its own is an
    opinion, and this one is meant to be arguable."""

    def as_dict(self) -> dict[str, Any]:
        return {
            "concern": self.concern,
            "subject": self.subject,
            "recommendation": self.recommendation,
            "because": self.because,
        }


def _identify(finding: Finding) -> str:
    return f"{finding.concern}:{finding.subject}"


def _parse(raw: str, known: dict[str, Finding]) -> list[Recommendation]:
    """Pull recommendations out of whatever the model replied with.

    Deliberately the same shape as `memory._parse_memories`, including its
    tolerance for a fenced block and for prose either side, because a model
    told to reply with JSON only will still sometimes explain itself first.

    An id that was not offered is dropped rather than repaired. That is the
    whole defence: the model can write any sentence it likes, and it cannot
    attach one to a finding that does not exist.
    """
    text = raw.strip()
    if "```" in text:
        text = max(text.split("```"), key=len).removeprefix("json").strip()
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1:
        return []
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []

    out: list[Recommendation] = []
    seen: set[str] = set()
    for item in parsed:
        if not isinstance(item, dict):
            continue
        key = str(item.get("for", "")).strip()
        advice = str(item.get("recommendation", "")).strip()
        finding = known.get(key)
        if finding is None or not advice or key in seen:
            if finding is None and key:
                log.info("dropped advice for an unknown finding: %r", key[:80])
            continue
        seen.add(key)
        out.append(
            Recommendation(
                concern=finding.concern,
                subject=finding.subject,
                recommendation=advice,
                because=f"{finding.summary} ({finding.evidence})",
            )
        )
    return out[:MAX_RECOMMENDATIONS]


def advise(
    findings: Sequence[Finding],
    inventory: Inventory,
    advisor: Advisor,
) -> list[Recommendation]:
    """What Kai would suggest, given what it has noticed about itself.

    Returns nothing - **without calling the model at all** - when there is
    nothing to advise about. That is not an optimisation: a model asked to find
    improvements in a system with no measured problems will find some, and they
    will be invented. No finding, no advice.

    Ordered as the findings were, which `critique.review` already sorted by
    severity, so the most serious thing is read first.
    """
    if not findings:
        return []

    known = {_identify(f): f for f in findings}
    described = "\n".join(
        f"- id: {key}\n  finding: {f.summary}\n  evidence: {f.evidence}"
        # The check's own words, which is where the diagnosis lives: "every
        # registered node is offline" is actionable and "62 failures" is not.
        # Without this the advice came back as "investigate why it is failing",
        # measured on the first live run.
        + (f"\n  the check said: {f.detail}" if f.detail else "")
        for key, f in known.items()
    )
    prompt = f"{BRIEFING}{inventory.as_briefing()}\n\nFindings:\n{described}\n"

    try:
        reply = advisor(prompt)
    except Exception as exc:  # pragma: no cover - depends on the caller
        # A model having a bad day must not take the console down with it. The
        # findings are still true and are still shown; only the commentary is
        # missing, which is the right thing to lose.
        log.warning("could not get advice: %s", exc)
        return []

    recommendations = _parse(reply, known)
    log.info("advised on %d of %d finding(s)", len(recommendations), len(findings))
    return recommendations
