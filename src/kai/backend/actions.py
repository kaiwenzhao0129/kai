"""What a task is allowed to do.

A task row names a key in this registry and supplies arguments. It never carries
code, and nothing here evaluates a string. That matters more than it looks:
after Module 13 a model can, indirectly, cause a task to be written, so "a task
can name arbitrary code" would mean "a model can run arbitrary code with one
level of indirection".

## The interesting action is `run_goal`

It hands a goal to the orchestrator, which means every gate still applies. A
scheduled run that wants to write **queues the writes and stops**, exactly as an
interactive one does, and a person approves them later at `/runs`.

That is the whole safety story for unattended operation, and it is worth stating
in one sentence: **unattended is not unsupervised.** Kai does the reading, the
reasoning and the proposing while nobody is watching, and the deciding still
waits for somebody who is.

## `notify` is here rather than in the tool registry

Deliberately, and it is the reason `specs/21-outbound.md` exists. A tool is
something a model can ask for; an action is something named in a task a person
wrote. Kai speaking to the user unprompted belongs on the second list, because
a message arriving on a phone under Kai's name must not be writable by
anything that merely got into a context window.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from kai.errors import NotificationError, UnknownActionError
from kai.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Context:
    """The assembled Kai, handed to an action.

    A bag rather than arguments, for the reason `Recorder.evaluate` uses one: an
    action should be able to want something this module has never heard of
    without changing the signature everything else is written against.
    """

    parts: Mapping[str, Any]

    def need(self, name: str) -> Any:
        part = self.parts.get(name)
        if part is None:
            raise UnknownActionError(f"this action needs {name!r}, which is not wired")
        return part


Action = Callable[[Mapping[str, Any], Context], str]
"""Does the work and returns one line describing what happened, for the log."""

SELF_CHECK_KEY = "self-check:"
"""The notification key family the self-check alerts under.

A prefix, not a key. What follows it is the sorted names of the failing checks,
so a *different* failure is a different notification and gets through the
deduplication window - while `outbound.resolve` can still find whichever one is
outstanding by looking for the family.
"""


def noop(arguments: Mapping[str, Any], context: Context) -> str:
    """Does nothing, on purpose. For proving a schedule fires."""
    return str(arguments.get("detail", "nothing to do"))


def run_goal(arguments: Mapping[str, Any], context: Context) -> str:
    """Plan a goal and work it. Writes queue for approval rather than running."""
    goal = str(arguments.get("goal", "")).strip()
    if not goal:
        raise ValueError("run_goal needs a 'goal'")

    orchestrator = context.need("orchestrator")
    run = orchestrator.advance(orchestrator.start(goal).id)
    waiting = len(run.queued)
    tail = f", {waiting} write(s) awaiting approval" if waiting else ""
    return f"run #{run.id} {run.status.value}, {len(run.steps)} steps{tail}"


def refresh_nodes(arguments: Mapping[str, Any], context: Context) -> str:
    """Probe every machine and record what answered."""
    nodes = context.need("nodes")
    probed = nodes.refresh()
    present = [n.name for n in probed if n.present]
    return f"{len(present)}/{len(probed)} present: {', '.join(present) or 'none'}"


CONSOLIDATE_PER_RUN = 3
"""Conversations distilled per scheduled run, at most. Each is two generations;
three bounds a run to well under a minute of the GPU, and the next run fifteen
minutes later takes the rest."""


def consolidate_memory(arguments: Mapping[str, Any], context: Context) -> str:
    """Distil finished conversations now, if Kai is quiet - not only at night.

    The nightly pass already reads every conversation that has gone an hour
    without a turn. This runs the same pass during the day, so a conversation
    from the morning is summarised by the afternoon instead of after midnight.
    It stands aside while anyone is talking to Kai: distilling takes the same
    GPU as a reply.
    """
    from datetime import UTC, datetime

    from kai.backend.nightly import distil_settled, distilling_brain

    memory = context.need("memory")
    brain, interface = distilling_brain(
        context.need("config"),
        context.need("brain"),
        context.parts.get("interface"),
        context.parts.get("brains"),
    )
    config = context.need("config").memory
    quiet = float(arguments.get("quiet_minutes", config.consolidate_quiet_minutes))
    last = memory.last_activity()
    if last is not None:
        idle = (datetime.now(UTC) - last).total_seconds() / 60
        if idle < quiet:
            return f"not now: the last turn was {idle:.1f} min ago (quiet is {quiet:g})"
    done = distil_settled(
        config,
        memory=memory,
        brain=brain,
        interface=interface,
        knowledge=context.parts.get("knowledge"),
        limit=int(arguments.get("limit", CONSOLIDATE_PER_RUN)),
    )
    return f"distilled {done} conversation{'' if done == 1 else 's'}"


def self_check(arguments: Mapping[str, Any], context: Context) -> str:
    """Run the behavioural checks, report the tally, and say so if it is bad.

    Notifying is on unless the task's arguments turn it off, which is a
    deliberate choice about who has to remember what. Outbound has no channel
    configured by default, so this is inert until somebody sets one up - and
    once they do, the task that has been quietly detecting outages since Module
    20 starts telling them without anyone having to know it needed editing.
    """
    recorder = context.need("recorder")
    results = recorder.evaluate(dict(context.parts), only=arguments.get("name"))
    tally: dict[str, int] = {}
    for result in results:
        tally[result.verdict.value] = tally.get(result.verdict.value, 0) + 1
    failing = [r for r in results if r.verdict.value == "fail"]
    summary = ", ".join(f"{n} {k}" for k, n in sorted(tally.items()))

    if arguments.get("notify", True):
        summary += (
            _report_failures(failing, context) if failing else _report_recovery(context)
        )
    return summary + (
        f" - failing: {', '.join(r.name for r in failing)}" if failing else ""
    )


def _report_failures(failing: list[Any], context: Context) -> str:
    """Tell the user which checks are failing, if there is any way to.

    `context.parts.get`, not `context.need`: an installation with no outbound
    wired must keep getting its self-check, not start failing it.

    **The body is built from `name` and `expected` and never from `observed`.**
    Those two are literals in `kai/observability/checks.py`; `observed` is
    whatever the check saw, and for `brain-answers` that can include the
    model's own words. A notification is the one place model text must not
    reach unquoted (`docs/outbound.md`), and the cheapest way to guarantee it
    is to compose only from strings that are in the source.
    """
    outbound = context.parts.get("outbound")
    if outbound is None:
        return ""
    count = len(failing)
    deliveries = outbound.notify(
        title=f"Kai self-check: {count} failing",
        body="\n".join(f"{r.name} - expected {r.expected}" for r in failing),
        key=SELF_CHECK_KEY + ",".join(sorted(r.name for r in failing)),
    )
    sent = [d for d in deliveries if d.delivered]
    if sent:
        return f" - notified via {', '.join(d.channel for d in sent)}"
    why = deliveries[0].detail if deliveries else "nothing to send through"
    return f" - not notified ({why})"


def _report_recovery(context: Context) -> str:
    """Say that the checks are clean again, if we said they were not.

    Only when something is outstanding. `outbound.resolve` is what enforces
    that, and it matters: a self-check that announced "all fine" every thirty
    minutes would be a notification channel nobody reads by the end of the day,
    which costs exactly the alert this whole module exists to deliver.

    Keyed by prefix rather than by name, because the alert's key carries *which*
    checks were failing and that can change while the fault is open. One failure
    becoming two rewrites the key; what has to be resolved is whichever
    notification actually went out.
    """
    outbound = context.parts.get("outbound")
    if outbound is None:
        return ""
    deliveries = outbound.resolve(
        prefix=SELF_CHECK_KEY,
        title="Kai self-check: recovered",
        body="Every check that was failing now passes.",
    )
    if not deliveries:
        return ""
    sent = [d for d in deliveries if d.delivered]
    return (
        f" - recovery notified via {', '.join(d.channel for d in sent)}"
        if sent
        else " - recovery not notified"
    )


ADVICE_KEY = "self-advice:"
"""The notification key family for advice waiting to be read.

A prefix like `SELF_CHECK_KEY`, and what follows it is the sorted
`concern:subject` pairs the advice is about - so a *different* problem gets
through the deduplication window while the same one, still unread a day later,
does not arrive again.
"""


def self_advice(arguments: Mapping[str, Any], context: Context) -> str:
    """Notice what has been going wrong, reason about it, and stop there.

    Module 37 has worked since it was built and has only ever run when somebody
    opened `/console` or posted `/observability/advice`. That is a system that
    notices its own problems exactly as often as a person remembers to ask,
    which on the evidence of this project is not often: its first live
    recommendation was to mount the backup disk, and the disk had been
    unmounted for six days.

    So this is the same question on a schedule. It is **not** auto-created the
    way `self-check` is (`ensure_self_check`), because it costs a `REASONING`
    generation and a person should choose the interval:

        POST /tasks {"name": "self-advice", "action": "self_advice",
                     "every_minutes": 1440}

    ## What it is allowed to do

    Nothing. It reasons and it says that it has reasoned. `specs/phase-5.md` §7
    is explicit - *"Kai never rewrites itself. It may detect, reason, propose,
    explain and prepare"* - and the way that stays true is that there is nothing
    here to approve and no id to press.

    ## Why the notification carries no advice

    The body is built from counts and from each finding's `concern` and
    `subject`, which are literals in `kai/observability/critique.py` and the
    names of checks and models. **Never from `recommendation`**, which the model
    wrote: `docs/outbound.md` forbids a model composing an outbound message, and
    the reason is that a notification arriving under Kai's name is the one
    channel a person has no reason to doubt. The advice itself is read where
    model text belongs - `/console`, or `POST /observability/advice`.
    """
    from kai.backend.advice import advice_from

    recorder = context.need("recorder")
    recommendations = advice_from(
        recorder,
        context.need("interface"),
        context.need("brain"),
        context.need("nodes"),
        context.need("tools"),
        context.need("config"),
    )
    if not recommendations:
        # Two different quiet outcomes, and the distinction is worth keeping:
        # nothing is wrong, or something is wrong and the advisor had nothing
        # to say about it. Neither notifies.
        return "nothing to advise on"

    subjects = sorted({f"{r.concern}:{r.subject}" for r in recommendations})
    if arguments.get("notify", True):
        outbound = context.parts.get("outbound")
        if outbound is not None:
            deliveries = outbound.notify(
                title=f"Kai has {len(recommendations)} suggestion(s) about itself",
                # Literals and slugs only. See the docstring.
                body="About: "
                + ", ".join(subjects)
                + "\nRead them at /console or POST /observability/advice.",
                key=ADVICE_KEY + ",".join(subjects),
            )
            sent = [d for d in deliveries if d.delivered]
            if sent:
                return (
                    f"{len(recommendations)} recommendation(s) about "
                    f"{', '.join(subjects)} - notified via "
                    f"{', '.join(d.channel for d in sent)}"
                )
    return f"{len(recommendations)} recommendation(s) about {', '.join(subjects)}"


def notify(arguments: Mapping[str, Any], context: Context) -> str:
    """Send the user a message a person already wrote.

    The wording is `title` and `body` from the task's own arguments. Nothing
    here reads state, asks a model, or interpolates anything: a task is a thing
    somebody wrote down, and this action sends exactly what they wrote.

    Raises when nothing got through, which marks the task `failing` and puts it
    in `GET /tasks`. That is the only honest place to report it - the channel
    that would have told you is the one that just did not work.
    """
    outbound = context.need("outbound")
    title = str(arguments.get("title", "")).strip()
    if not title:
        raise ValueError("notify needs a 'title'")

    raw_key = arguments.get("key")
    deliveries = outbound.notify(
        title=title,
        body=str(arguments.get("body", "")),
        key=str(raw_key) if raw_key else None,
    )
    sent = [d for d in deliveries if d.delivered]
    if sent:
        return f"sent via {', '.join(d.channel for d in sent)}"
    if not deliveries:
        raise NotificationError("no channel accepted the notification")
    first = deliveries[0]
    if first.state.value in {"suppressed", "refused"}:
        return f"not sent: {first.detail}"
    raise NotificationError(
        "every channel failed: "
        + "; ".join(f"{d.channel}: {d.detail}" for d in deliveries)
    )


def write_diary(arguments: Mapping[str, Any], context: Context) -> str:
    """Write any day that is still owed an entry."""
    from kai.backend import nightly

    written = nightly.catch_up(
        diary=context.need("diary"),
        memory=context.need("memory"),
        brain=context.need("brain"),
        personality=context.need("personality"),
    )
    return f"{written} entr{'y' if written == 1 else 'ies'} written"


def speak_up(arguments: Mapping[str, Any], context: Context) -> str:
    """Say something first, on her own page. See `backend/speakup.py`.

    Arguments, all optional: `hint` (a nudge for the model - "it is evening,
    Kaiwen may be winding down"), `quiet_minutes` (default 20).
    """
    from datetime import UTC, datetime

    from kai.backend import mood as mood_marker
    from kai.backend import speakup
    from kai.backend.context import ContextBuilder, Grounding
    from kai.router import TaskKind

    device = context.need("device")
    if device.subscriber_count == 0:
        return "not said: nobody has her page open"
    memory = context.need("memory")
    quiet = float(arguments.get("quiet_minutes", speakup.QUIET_MINUTES))
    last = memory.last_activity()
    if last is not None:
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        if (datetime.now(UTC) - last).total_seconds() < quiet * 60:
            return "not said: a conversation is under way"

    config = context.need("config")
    grounding = Grounding(
        location=config.backend.location,
        pinned=config.backend.pinned,
        diary=context.parts.get("diary"),
    )
    # Her own state only: no memory recall, no inbound events, no tools.
    block, _, _ = ContextBuilder(
        knowledge=context.parts.get("knowledge"),
        mood=context.parts.get("mood"),
        grounding=grounding,
    ).recall("")
    hint = str(arguments.get("hint", "")).strip()
    personality = context.parts.get("personality")
    system = personality.system_prompt() if personality is not None else None
    if block:
        system = f"{system}\n\n{block}" if system else block
    reply = context.need("interface").text(
        speakup.PROMPT.format(hint=f"{hint} " if hint else ""),
        kind=TaskKind.CHAT,
        system=system,
    )
    felt, reply = mood_marker.split(reply)
    text = speakup.clean(reply)
    if text is None:
        return "not said: nothing worth saying"

    # Recorded as her turn in a fresh conversation the page then adopts, so a
    # reply continues from it and tonight's diary knows she said it.
    conversation = memory.start_conversation("Kai spoke first")
    memory.add_turn(conversation.id, "assistant", text)
    line = context.need("said").add(text, conversation.id)
    if felt:
        mood = context.parts.get("mood")
        if mood is not None:
            mood.felt(felt)
    device.update(said=line.id, emotion=felt or None)
    return f"said #{line.id}: {text[:80]}"


def _not_mid_uncensored(action: Action) -> Action:
    """Run `action` - unless the owner is in an uncensored conversation and the
    uncensored model sits where the everyday one would. The action needs the
    everyday model, and loading it would swap Rocinante out under the next
    message (20 s each way). Only for actions that catch up later: the diary
    writes every owed day, the advisor asks again next interval."""

    def guarded(arguments: Mapping[str, Any], context: Context) -> str:
        from kai.backend import adult
        from kai.backend.nightly import chat_model_displaced

        if adult.ACTIVITY.recent() and chat_model_displaced(context.need("config")):
            return "not now: an uncensored conversation is under way"
        return action(arguments, context)

    guarded.__name__ = getattr(action, "__name__", "action")
    guarded.__doc__ = action.__doc__
    return guarded


BUILTIN: dict[str, Action] = {
    "noop": noop,
    "run_goal": run_goal,
    "refresh_nodes": refresh_nodes,
    "self_check": self_check,
    "consolidate_memory": consolidate_memory,
    "self_advice": _not_mid_uncensored(self_advice),
    "notify": notify,
    "write_diary": _not_mid_uncensored(write_diary),
    "speak_up": speak_up,
}


class Registry:
    """The actions a task may name."""

    def __init__(self, actions: Mapping[str, Action] | None = None) -> None:
        self._actions = dict(BUILTIN if actions is None else actions)

    def register(self, name: str, action: Action) -> None:
        self._actions[name] = action

    def get(self, name: str) -> Action:
        action = self._actions.get(name)
        if action is None:
            raise UnknownActionError(
                f"no action named {name!r}; known: {', '.join(sorted(self._actions))}"
            )
        return action

    def names(self) -> list[str]:
        return sorted(self._actions)

    def __contains__(self, name: str) -> bool:
        return name in self._actions
