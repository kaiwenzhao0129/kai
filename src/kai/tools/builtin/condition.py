"""Kai's own condition, readable by Kai.

The same gap as `diary.py`, one layer further in, and it is the one
`specs/phase-5.md` §8 names as the acceptance test for the whole phase:

    "What have you noticed about yourself lately?"

On 2026-09-14 the eGPU dropped off the bus. Observability noticed within thirty
minutes, the watchdog behaved, `/console` showed it, and the audit's verdict on
Kai's own part in it was one word: *no*. Modules 20, 36 and 37 had the answer
and the only participant who could not reach any of it was Kai.

So this is a connection, not a capability. Nothing here measures anything: it
reads what `Recorder` already recorded and what `critique.py` already
concluded, and puts it where the model can see it.

## Why it is READ, and cheap

`health()` is one indexed read and `critique()` reads recorded history - no
check is run, no model is called, nothing is written. That matters for a tool
the model may reach for mid-sentence: `/observability/advice` costs a
`REASONING` generation and is therefore deliberately **not** here. Asking what
is wrong is cheap; asking what to do about it is a separate, slower question
that stays a person's to ask (`docs/outbound.md`, `specs/37-upgrade-advisor.md`).

## What the model is allowed to do with it

Read it and talk about it. This tool is how Kai *says* something is wrong; it
is not how anything gets fixed. A model cannot run a check, clear a finding,
apply advice or notify anybody from here - `notify` is an action precisely
because it must not be a tool.

The text includes each check's `observed`, which is composed by
`kai/observability/checks.py` from literals and measurements. That is fine as
tool output, which arrives labelled as data (`agent.TOOL_PREAMBLE`), and would
not be fine in a notification - which is why the notification built from these
same checks uses `name` and `expected` only.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kai.logging import get_logger
from kai.tools.base import Parameter, Permission, Result

log = get_logger(__name__)

MAX_FINDINGS = 6
"""Findings are one per concern per subject, so a badly broken machine can
produce a dozen. Six is enough to characterise what is wrong without a tool
that can quietly fill a context window on a bad day."""

DETAIL_CHARS = 300
"""Per finding. `detail` is what the check last said verbatim, and it is the
part a person can act on - so it is trimmed rather than dropped."""


def _state(condition: Any) -> str:
    """One word for what the data is, so a caller need not re-derive it.

    Ordered by what a person would want to hear first: something is actually
    wrong, then something could not be measured, then nothing is known, then
    the good case. `unknown` covers both an empty database and verdicts too old
    to mean anything, because the model's honest answer is the same either way.
    """
    if condition.failing:
        return "failing"
    if condition.unavailable:
        return "unavailable"
    if not condition.known:
        return "unknown"
    return "healthy"


def _finding(finding: Any) -> str:
    head = f"- [{finding.severity.value}] {finding.summary}"
    body = f"  evidence: {finding.evidence}"
    if finding.detail:
        detail = finding.detail.strip()[:DETAIL_CHARS]
        body += f"\n  last said: {detail}"
    return f"{head}\n{body}"


class ReadOwnCondition:
    """Report what Kai's own checks and critique say about Kai."""

    name = "read_own_condition"
    description = (
        "Read how you have been functioning lately: which of your own health "
        "checks are failing and for how long, and what your self-critique has "
        "noticed going wrong. Use it whenever the user asks how you are, "
        "whether anything is wrong with you, what you have noticed about "
        "yourself, or why you have been slow or unreliable. This reports "
        "problems with Kai itself, not facts about the host machine - "
        "system_status does that."
    )
    permission = Permission.READ
    parameters: tuple[Parameter, ...] = ()

    def __init__(self, recorder: Any) -> None:
        self._recorder = recorder

    def run(self, arguments: Mapping[str, Any]) -> Result:
        del arguments  # nothing to ask for; the question has one answer

        condition = self._recorder.condition()
        findings = list(self._recorder.critique())
        data = {
            "state": _state(condition),
            "checks": condition.ran,
            "failing": len(condition.failing),
            "unavailable": len(condition.unavailable),
            "stale": condition.stale,
            "findings": len(findings),
            "concerns": sorted({f.concern for f in findings}),
        }

        if condition.healthy and not findings:
            # Absence is an answer, and a specific one - the same argument
            # `read_diary` makes. Note what this no longer claims: it says so
            # only when checks have actually run, recently, and all passed.
            # "Nothing is wrong" from an empty database was a confident claim
            # from no evidence, in the one tool whose job is noticing that
            # something is. See `kai/observability/state.py`.
            when = (
                f", last run {condition.last_run:%H:%M}"
                if condition.last_run is not None
                else ""
            )
            return Result(
                tool=self.name,
                ok=True,
                output=(
                    f"Nothing is wrong that you can measure. {condition.ran} "
                    f"check(s) all passing{when}, and your self-critique found "
                    f"nothing in its window."
                ),
                data=data,
            )

        blocks = []
        lines = condition.lines()
        if lines:
            blocks.append("Your own checks say:\n" + "\n".join(lines))
        if findings:
            shown = findings[:MAX_FINDINGS]
            more = len(findings) - len(shown)
            noticed = "What has been going wrong lately:\n" + "\n".join(
                _finding(f) for f in shown
            )
            if more:
                noticed += f"\n- and {more} further finding(s), not shown"
            blocks.append(noticed)

        log.info(
            "reported own condition: %s, %d finding(s)", data["state"], len(findings)
        )
        return Result(
            tool=self.name,
            ok=True,
            output="\n\n".join(blocks),
            data=data,
        )


def condition_tools(recorder: Any) -> tuple:
    """The condition tool, when there is a recorder.

    Registered separately like `diary_tools` and `vision_tools`, for the same
    reason: a deployment assembled without a recorder should offer no tool
    rather than one that always answers "nothing is wired up".
    """
    if recorder is None:
        return ()
    return (ReadOwnCondition(recorder),)
