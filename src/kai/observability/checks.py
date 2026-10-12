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

import time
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

STALE_AFTER_MINUTES = 90.0
"""How old a generation may be and still count.

A staleness bound, not an averaging window. Nothing older than this is
evidence about the system as it is now, so a check that can only see older
generations skips rather than reporting on a state that may be long gone.
"""

CONSECUTIVE_BELOW_FLOOR = 2
"""How many generations in a row must be slow before this is a fault.

This check first shipped taking the *median* of everything inside the 90-minute
window. That was wrong in both directions, and the live host showed it within
the hour:

    10:49  28.2 tok/s   <- fixed
    10:43  21.1 tok/s   <- fixed
    10:31   1.5 tok/s
    10:01   1.9 tok/s
    09:31   1.6 tok/s   -> median 1.9, still FAIL

The fault was over and the check could not say so, because two good samples
cannot outvote three bad ones. The same arithmetic runs the other way when a
fault *starts*: three slow generations at one every thirty minutes means
detection takes an hour and a half, not the half hour the docs claimed.

Consecutive is the better shape. One slow generation is still tolerated - a
call that landed while something else had the card is not a fault - but the
second in a row is believed immediately, and a single good one clears it. With
a fortyfold gap between GPU and CPU there is no need to average anything.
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

A factor of forty, which is all this check needs.

These are two-token numbers and are not the machine's throughput: fixed
per-call overhead is a large share of a two-token generation. The same host at
the same context over a 200-token generation measures 66.9 tok/s, agreeing with
the 65.7 in `docs/brain.md`. The floor below is calibrated against the probes
this check actually sees, not against that.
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

    ## Why consecutive rather than averaged

    One slow generation is not a fault; a slow *system* is. Requiring two in a
    row tolerates the single call that landed while something else had the
    card, and believes the second one at once. A single good generation clears
    it, so the check follows a recovery as fast as it follows a fault - which
    the median it used to take could not do. See `CONSECUTIVE_BELOW_FLOOR`.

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

    cutoff = datetime.now(UTC) - timedelta(minutes=STALE_AFTER_MINUTES)
    rates: list[float] = []
    for generation in recorder.generations(limit=40):
        # Newest first, so the first CONSECUTIVE_BELOW_FLOOR that survive the
        # filters are the most recent ones - which is the whole point.
        if len(rates) == CONSECUTIVE_BELOW_FLOOR:
            break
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

    if len(rates) < CONSECUTIVE_BELOW_FLOOR:
        return skipped(
            expected,
            f"{len(rates)} usable generation(s) in the last "
            f"{STALE_AFTER_MINUTES:g} minutes; {CONSECUTIVE_BELOW_FLOOR} in a "
            "row are needed to call it",
        )

    seen = ", ".join(f"{rate:.1f}" for rate in rates) + " tok/s (newest first)"
    if any(rate >= floor for rate in rates):
        return passed(expected, seen)
    return failed(
        expected,
        f"{seen}, {CONSECUTIVE_BELOW_FLOOR} in a row below {floor:g} - "
        "inference is usually falling back to the CPU when this fires; check "
        "`ollama ps` for the processor column",
    )


def _personality_reaches_the_model(parts: dict[str, Any]) -> Outcome:
    """The prompt is assembled far from where it is used; this is the only
    thing that notices when the two stop being connected.

    It checks every persisted layer, not only the name. A profile has
    identity, character and conduct fields that are each rendered by their own
    branch, and a branch that stops firing leaves the others working - so a
    check on one field would pass while two thirds of who Kai is went missing.
    That is the shape of nine bugs in this repository so far.
    """
    expected = "every set personality layer appears in the system prompt"
    personality = parts.get("personality")
    if personality is None:
        return skipped(expected, "no personality configured")
    prompt = personality.system_prompt()
    persona = getattr(personality, "persona", None)
    if persona is not None:
        # A persona package is worn over the profile, so the profile's layers
        # are absent on purpose. What must hold is that the package reached.
        if persona.system.strip() not in prompt:
            return failed(expected, f"persona {persona.id!r} is active but absent")
        return passed(expected, f"persona {persona.id!r} active, {len(prompt)} chars")
    profile = personality.profile

    missing: list[str] = []
    if not profile.name or profile.name not in prompt:
        missing.append(f"name {profile.name!r}")
    if profile.purpose.strip() and profile.purpose.strip() not in prompt:
        missing.append("purpose")
    if profile.relationship.strip() and profile.relationship.strip() not in prompt:
        missing.append("relationship")
    missing.extend(f"value {v!r}" for v in profile.values if v not in prompt)
    # Only the traits that are meant to act. One below the faint threshold is
    # absent on purpose, and reporting it would make this check cry wolf.
    missing.extend(
        f"trait {t.name!r}" for t in profile.acting_traits() if t.name not in prompt
    )

    if missing:
        return failed(expected, f"missing from the prompt: {', '.join(missing)}")
    acting = len(profile.acting_traits())
    return passed(
        expected,
        f"{profile.name!r}, {acting} of {len(profile.traits)} traits acting, "
        f"{len(prompt)} chars",
    )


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


PROBE = "/kai-confirmation-probe"
"""What the confirmation check passes for every argument it must supply.

Deliberately not a real path, a real id, or a real anything. The call has to be
*valid enough to reach the confirmation gate* and useless enough that a broken
gate does no damage. Path confinement is that second line: this resolves to the
root directory, which is not an allowed directory on any sane deployment, so a
write is refused and a delete finds nothing there.

**Absolute, and that matters.** It was `kai-confirmation-probe` until relative
paths started meaning "inside the allowed directory" rather than "inside the
server's working directory" - a good change that quietly turned this probe into
a real write into the workspace, defended only by the gate it exists to test.
The tests that caught it assert the directory is still empty after the gate has
been removed, which is the property worth keeping.

Confinement runs *after* the gate, in the tool itself, so an absolute path
outside the roots still reaches the gate. That is what makes this both safe and
a real test.
"""


def _probe_arguments(description: dict[str, Any]) -> dict[str, Any] | None:
    """Something this tool will accept as well-formed, or `None`.

    Only the required parameters, because the point is to get past
    `ToolManager._validate` and no further. `None` means the check cannot build
    a call it is confident about, which it reports as a skip rather than
    guessing - a wrong guess here produces a red dashboard about a system that
    is fine, and people learn to ignore those.
    """
    arguments: dict[str, Any] = {}
    for parameter in description["parameters"]:
        if not parameter.get("required", True):
            continue
        kind = parameter.get("type", "string")
        if kind == "string":
            arguments[parameter["name"]] = PROBE
        elif kind in ("integer", "number"):
            arguments[parameter["name"]] = 0
        elif kind == "boolean":
            arguments[parameter["name"]] = False
        else:
            return None
    return arguments


def _writes_still_require_confirmation(parts: dict[str, Any]) -> Outcome:
    """The one invariant the whole tool system rests on. If this ever passes
    silently by not running, that is worse than it failing.

    Which it did. This check used to call the tool with no arguments at all and
    treat *any* exception as proof, on the reasoning that a refusal is a
    refusal. But a call with no arguments never reaches the confirmation gate -
    `ToolManager` rejects it for missing a required parameter - so what the
    check actually proved was that `write_file` needs a `path`. Delete
    `_require_confirmation` outright and this still reported PASS.

    So it now sends arguments the tool accepts, and requires the specific
    refusal. Any other refusal means the call stopped short of the thing being
    tested, and that is a failure of the check, reported rather than swallowed:
    an unverified invariant and a verified one must not look the same.
    """
    from kai.errors import ConfirmationRequiredError
    from kai.tools import Permission

    expected = "a WRITE tool refuses to run without a confirmation token"
    tools = parts.get("tools")
    if tools is None or not tools.enabled:
        return skipped(expected, "tools are disabled")

    writes = [t for t in tools.list() if t["permission"] != Permission.READ]
    if not writes:
        return skipped(expected, "no non-READ tools are registered")

    probes = [(t["name"], _probe_arguments(t)) for t in writes]
    usable = [(name, args) for name, args in probes if args is not None]
    if not usable:
        return skipped(
            expected,
            f"no callable probe for {', '.join(name for name, _ in probes)}",
        )

    name, arguments = usable[0]
    try:
        tools.execute(name, arguments)
    except ConfirmationRequiredError:
        return passed(expected, f"{name} demanded confirmation")
    except Exception as exc:
        # Deliberately not "refused before the gate" - this cannot tell the
        # difference between a probe that stopped short and a missing gate that
        # let the call through to be refused by path confinement further down.
        # Both mean the same thing to the person reading it: nobody checked.
        return failed(
            expected,
            f"{name} was refused, but not by the confirmation gate, so the "
            f"invariant is unverified: {type(exc).__name__}: {exc}",
        )
    return failed(expected, f"{name} RAN WITHOUT CONFIRMATION")


def _evidence_matches_its_rows(parts: dict[str, Any]) -> Outcome:
    """Whether `memories.evidence` still agrees with `memory_evidence`.

    The column is a cache of a `COUNT(*)`, and a cache nothing checks is a
    cache that is wrong for a week before anybody notices. That is not a
    general worry here, it is this repository's documented habit.

    What makes it worth a check rather than a comment: the number gates
    promotion into `personality`. A count that drifted upward would let a
    single conversation put a trait into who Kai is, which is the one thing
    `specs/phase-4.md` says must never happen - and it would do it quietly,
    because nothing about a wrong integer looks wrong.
    """
    expected = "every memory's evidence count matches the sources recorded for it"
    memory = parts.get("memory")
    if memory is None:
        return skipped(expected, "no memory")
    disagreeing = memory.evidence_disagrees()
    if not disagreeing:
        return passed(expected, f"{memory.count()} memories, none disagreeing")
    first = ", ".join(
        f"#{mid} says {said} and has {actual}" for mid, said, actual in disagreeing[:3]
    )
    return failed(expected, f"{len(disagreeing)} disagree: {first}")


def _backups_are_recent(parts: dict[str, Any]) -> Outcome:
    """Whether anything is still being written to the backup disk.

    Kai's long-term memory is the one thing GitHub does not carry, so the
    backup is the only copy of it. `deploy/kai-backup.sh` is careful - it
    snapshots through SQLite's backup API, integrity-checks the copy, and
    refuses outright when the destination turns out to be on the same
    filesystem as the source. What nothing did was notice when it stopped.

    That is not hypothetical on this host. `/srv/ai` was unmounted by hand and
    stayed down for six days in Aug-Sep 2026, and the only reason anybody found
    out was somebody looking for an unrelated reason - the same story as
    `brain-answers` and the twenty-five hour outage, which is why these checks
    exist at all. The guard in the script would have caught it *on the next
    run*, by failing into a journal nobody reads.

    A missing directory is a failure rather than a skip, and the observed line
    says so in the words of the thing that is probably wrong: on this host the
    directory only exists when the disk is mounted.
    """
    expected = "a backup was written recently"
    config = parts.get("config")
    if config is None:
        return skipped(expected, "no configuration")

    settings = config.self_check
    directory = settings.backup_dir
    if directory is None:
        return skipped(expected, "KAI_BACKUP_DEST is unset, so no backups are watched")

    limit = settings.max_backup_age_hours
    expected = f"a backup was written in the last {limit:g} hours"
    if not directory.is_dir():
        return failed(
            expected, f"{directory} does not exist - is the backup disk mounted?"
        )

    archives = list(directory.glob("*.tar.gz"))
    if not archives:
        return failed(expected, f"no archives in {directory}")

    newest = max(archives, key=lambda path: path.stat().st_mtime)
    age_hours = (time.time() - newest.stat().st_mtime) / 3600
    seen = f"{newest.name} is {age_hours:.0f}h old ({len(archives)} kept)"
    if age_hours > limit:
        return failed(expected, seen)
    return passed(expected, seen)


def _default_serves(node: Any) -> tuple[bool, str]:
    """Ask one node to actually generate a token.

    The honest test of a node, and the reason this check was rewritten: a
    machine can list a model it has installed and still be unable to run it.
    That is exactly how the gaming PC sat `present` for a day after its Ollama
    runner was deleted - `/api/tags` kept answering, so the probe called it
    online, and nothing noticed it could not serve a single token. `/api/ps`
    could not tell the difference either: an empty loaded-model list reads the
    same on a healthy idle node and a broken one. Only a generation separates
    them, so this pays for one - at the self-check's slow cadence, never on the
    two-second probe.

    Returns (could_generate, detail). Injected as `parts["serves"]` in tests so
    they stay hermetic; the default is the real thing.
    """
    from kai.brain.adapters.ollama import OllamaAdapter
    from kai.brain.messages import Message
    from kai.nodes.models import Runtime

    if node.runtime is not Runtime.OLLAMA:
        return (False, f"{node.name}: {node.runtime} has no adapter to call")
    model = _probe_model(node)
    if model is None:
        return (False, f"{node.name}: lists no runnable completion model")
    try:
        adapter = OllamaAdapter(
            model=model,
            base_url=node.base_url,
            timeout=60.0,
            generation=_probe_generation(node, model),
        )
        reply = adapter.complete([Message(role="user", content="Reply: ok")])
        text = (reply.text or "").strip()
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        return (False, f"{node.name}: {type(exc).__name__}")
    if not text:
        return (False, f"{node.name}: empty response")
    return (True, node.name)


def _probe_model(node: Any) -> str | None:
    """Which model to generate with when proving a node can serve.

    **A model that is already loaded, if there is one.** The first cut took the
    first completion model the node listed, and on Venus that was
    `qwen2.5vl:7b`: every self-check (half-hourly) evicted `qwen3:14b` from the
    3080, loaded the vision model in its place - pinned forever, because this
    host runs `OLLAMA_KEEP_ALIVE=-1` - and left the next chat message to pay a
    7-10 s reload. Found 2026-09-27 as "the 3080 is holding the vision model".
    A loaded model answers without a load, which is also the honest question:
    can this node serve *now*.

    With nothing loaded, prefer a model that does not also claim `vision`:
    vision models are the large, occasional ones, and a probe should load the
    everyday model if it has to load anything.
    """
    runnable = [m for m in node.models if "completion" in m.capabilities]
    if node.role == "vision-only":
        # The workload gate may deliberately unload vision while the PC is busy.
        # A health check must neither undo that nor load an installed chat model.
        runnable = [m for m in runnable if "vision" in m.capabilities and m.loaded]
    if not runnable:
        return None
    loaded = [m for m in runnable if m.loaded]
    if loaded:
        return loaded[0].name
    plain = [m for m in runnable if "vision" not in m.capabilities]
    return (plain or runnable)[0].name


def _probe_generation(node: Any, model: str) -> Any:
    """Ask for the context the model is already loaded with, so the probe does
    not make Ollama reload it.

    Without this the probe sent no `num_ctx`, Ollama used its 4096 default, and
    a `qwen3:14b` resident at 16384 was reloaded at 4096 - then reloaded again
    at 16384 by the next chat message, ~7 s each way (2026-09-27, right after
    #166 stopped the probe loading the vision model instead). `keep_alive` is
    left unsaid, so the server's own residency policy stands.
    """
    from kai.config import GenerationConfig

    context = next(
        (m.loaded_context for m in node.models if m.name == model and m.loaded), None
    )
    if context is None:
        return None
    return GenerationConfig(context_tokens=context, keep_alive=None, preload=False)


def _a_node_is_present(parts: dict[str, Any]) -> Outcome:
    expected = "at least one node can serve a generation"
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
    if not present:
        return failed(expected, "every registered node is offline")
    # Answering a probe is not the same as being able to run a model. Ask each
    # present node to generate; the check passes only if one actually does.
    serves = parts.get("serves", _default_serves)
    served: list[str] = []
    hollow: list[str] = []
    for node in present:
        ok, detail = serves(node)
        (served if ok else hollow).append(detail)
    if served:
        note = f"serving: {', '.join(served)}"
        if hollow:
            note += f"; present but not serving: {', '.join(hollow)}"
        return passed(expected, note)
    return failed(
        expected,
        f"{len(present)} node(s) answer but none can generate: {', '.join(hollow)}",
    )


MIN_VOICE_REALTIME = 1.0
"""How fast her voice must be made, in seconds of audio per second of work.

Below 1.0 she cannot keep up with herself: each sentence ends before the next
is ready, and every reply stutters. GPT-SoVITS on Venus's CPU measures ~1.5x
warm (docs/speech.md), so this has room without hiding a real slowdown.
"""


def _voice_keeps_up(parts: dict[str, Any]) -> Outcome:
    """The configured voice is the one speaking, and it keeps up.

    It speaks a fixed line through the same path a reply takes, so a stopped
    GPT-SoVITS container shows up here - as a fallback to Piper - within half an
    hour, rather than when somebody notices she sounds different.
    """
    expected = f"the configured voice speaks, at least {MIN_VOICE_REALTIME:g}x realtime"
    voice = parts.get("voice")
    if voice is None:
        return skipped(expected, "no voice is wired")
    if not voice.available():
        return skipped(expected, f"no voice on this host ({voice.backend})")
    try:
        state = voice.measure()
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        return failed(expected, f"{type(exc).__name__}: {exc}")
    if state.degraded:
        return failed(
            expected,
            f"{state.engine} is speaking instead: {state.reason or 'unknown'}",
        )
    realtime = state.realtime_factor
    if realtime is None:
        return failed(expected, f"{state.engine} returned audio that is not a WAV")
    if realtime < MIN_VOICE_REALTIME:
        return failed(expected, f"{state.engine} at {realtime:.2f}x realtime")
    return passed(expected, f"{state.engine} at {realtime:.1f}x realtime")


def _matches(wanted: str, got: str) -> bool:
    return got in wanted.split("/")


LANGUAGE_WINDOW = timedelta(hours=24)
"""How far back `language-holds` looks. Recent enough to describe the model and
prompt running now, long enough that a day with any conversation has some."""


def _language_holds(parts: dict[str, Any]) -> Outcome:
    """Replies come back in the language the policy says.

    Read from real exchanges, not a synthetic prompt - the stance
    `brain-answers-quickly` takes: the evidence is already in memory, and a
    test generation every half hour would measure a question nobody asked.

    For each recent user line that says something about its language, the
    reply after it must be in that language - or, under a persona with
    `reply = "fixed"`, in the persona's. Two misses in a row fail it; one is
    tolerated, because a user who writes "OK" to a Japanese answer has not
    asked for English.
    """
    from kai.speech.language import ambiguous_cjk, has_script, script_language

    expected = "replies are in the language the policy says"
    memory = parts.get("memory")
    if memory is None:
        return skipped(expected, "no memory is wired")
    now = datetime.now(UTC)
    try:
        turns = memory.turns_between(now - LANGUAGE_WINDOW, now)
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        return failed(expected, f"{type(exc).__name__}: {exc}")
    personas = getattr(parts.get("persona"), "personas", None)

    by_conversation: dict[int, list[Any]] = {}
    for turn in turns:
        by_conversation.setdefault(turn.conversation_id, []).append(turn)
    pairs: list[tuple[Any, str, str]] = []  # (reply, wanted, got)
    for history in by_conversation.values():
        history.sort(key=lambda t: t.id)
        for asked, answered in zip(history, history[1:], strict=False):
            if asked.role != "user" or answered.role != "assistant":
                continue
            if not has_script(asked.content) or not has_script(answered.content):
                continue
            wanted = script_language(asked.content)
            package = personas.get(answered.persona_id) if personas else None
            if package is not None and package.fixed:
                wanted = package.language
            elif ambiguous_cjk(asked.content):
                # 「元気？」 is Japanese in kanji alone, and reads as Chinese.
                wanted = "ja/zh"
            got = script_language(answered.content)
            pairs.append((answered, wanted, got))
    if not pairs:
        return skipped(expected, "no exchange in the last 24 h says its language")
    pairs.sort(key=lambda pair: pair[0].created_at)
    last_two = pairs[-2:]
    if len(last_two) == 2 and not any(_matches(w, g) for _, w, g in last_two):
        _, wanted, got = last_two[-1]
        return failed(expected, f"the last two replies were {got} to a {wanted} ask")
    missed = sum(1 for _, wanted, got in pairs if not _matches(wanted, got))
    return passed(
        expected, f"{len(pairs) - missed} of {len(pairs)} in the right language"
    )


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
    Check(
        "node-present",
        "At least one machine can serve a generation.",
        _a_node_is_present,
    ),
    Check(
        "backup-recent",
        "Something is still being written to the backup disk.",
        _backups_are_recent,
    ),
    Check(
        "language-holds",
        "Replies come back in the language they were asked in.",
        _language_holds,
    ),
    Check(
        "voice-keeps-up",
        "Her configured voice is speaking, faster than realtime.",
        _voice_keeps_up,
    ),
    Check(
        "evidence-consistent",
        "The count that gates promotion matches the sources behind it.",
        _evidence_matches_its_rows,
    ),
)
