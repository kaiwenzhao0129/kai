"""The nightly jobs, and the wiring they need.

Composition, both of them, and this layer's by definition. The diary takes its
material and its model as injected callables so that it never imports memory or
the brain; memory takes its distiller the same way so that it never learns a
model exists. Somebody has to supply them, and the backend is the somebody. The
nightly run itself is a scheduling concern, which belongs to the service that
is already always-on rather than to a module that should stay a library.

Distillation runs **before** the diary, in the same pass, for a reason worth
stating: the diary reads the day's memories as part of its material, so the
order decides whether the entry is written knowing what the day was actually
about.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from functools import partial
from typing import Any

from kai.backend.interface import Interface
from kai.brain import Brain
from kai.config import DiaryConfig, MemoryConfig
from kai.diary import Diary, Entry, Source
from kai.logging import get_logger
from kai.memory import Kind, Memory
from kai.personality import Personality
from kai.router import Priority, TaskKind

log = get_logger(__name__)


class NightlyStop(threading.Event):
    """Stop switch that can also join its daemon worker during shutdown."""

    def __init__(self) -> None:
        super().__init__()
        self.thread: threading.Thread | None = None

    def shutdown(self, timeout: float = 7.0) -> None:
        self.set()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=timeout)
            if self.thread.is_alive():
                log.warning("nightly worker did not settle before shutdown")


SKIP_ROLES = frozenset({"system"})
"""System messages are Kai's own instructions, not part of anyone's day."""


def sources_from(memory: Memory):
    """A `Sources` callable reading the day out of memory.

    The flattening is the point: turns and memories arrive at the diary as one
    kind of thing, so the diary never learns that they were two.
    """

    def gather(start: datetime, end: datetime) -> Sequence[Source]:
        record = [
            Source(
                at=turn.created_at,
                kind="turn",
                who=turn.role,
                # One diary, and it should know who was talking: a line Kai
                # said as Rin is marked, so the entry is not written as if she
                # had said it in her own voice.
                text=(
                    f"(speaking as {turn.persona_id}) {turn.content}"
                    if turn.persona_id and turn.role == "assistant"
                    else turn.content
                ),
                persona=turn.persona_id,
            )
            for turn in memory.turns_between(start, end)
            if turn.role not in SKIP_ROLES
        ]
        record += [
            Source(at=item.updated_at, kind=item.kind.value, text=item.content)
            for item in memory.memories_between(start, end)
        ]
        return record

    return gather


def writer_from(brain: Brain, interface: Interface | None = None):
    """A `Writer` callable. One completion, no history, no tools.

    Routed when there is an interface to route through. A diary entry is
    ordinary prose about the day, so it is `CHAT` rather than the
    `CLASSIFICATION` its neighbouring summariser asks for - which is exactly the
    distinction that could not be expressed while both went to whatever
    `Config.brain` named.
    """

    def write(system: str, prompt: str) -> str:
        if interface is None:
            return brain.ask(prompt, system=system)
        # Nobody is waiting. This runs at 03:30 against a day that is over, so
        # it is the one caller that can honestly ask for the best model rather
        # than the nearest - which is what `Priority.QUALITY` is for, and what
        # nothing had ever asked for before Module 29.
        return interface.text(
            prompt, kind=TaskKind.CHAT, system=system, priority=Priority.QUALITY
        )

    return write


def write_day(
    day: date,
    *,
    diary: Diary,
    memory: Memory,
    brain: Brain,
    personality: Personality,
    interface: Interface | None = None,
) -> Entry | None:
    """Compose the four modules and write one day. Returns the entry or None."""
    return diary.write(
        day,
        sources=sources_from(memory),
        writer=writer_from(brain, interface),
        voice=personality.profile_prompt(),
        model=brain.model,
    )


def catch_up(
    *,
    diary: Diary,
    memory: Memory,
    brain: Brain,
    personality: Personality,
    interface: Interface | None = None,
) -> int:
    """Write every finished day that is still owed one. Returns how many."""
    written = diary.catch_up(
        sources=sources_from(memory),
        writer=writer_from(brain, interface),
        voice=personality.profile_prompt(),
        model=brain.model,
    )
    if written:
        log.info(
            "wrote %d diary entr%s",
            len(written),
            "y" if len(written) == 1 else "ies",
        )
    return len(written)


SUMMARY_PROMPT = """Summarise this conversation in three sentences or fewer,
in the third person, so that reading it a month from now says what it was about
and what came of it. Reply with the summary and nothing else.

Conversation:
"""


def summariser_from(brain: Brain, interface: Interface | None = None):
    """A `Summariser` callable: one string in, one string out.

    Separate from `writer_from` because the shapes genuinely differ - the diary
    is handed a voice as a system prompt, while a summary wants no personality
    at all. A summary written in character is a summary that has to be read
    past to find the facts.
    """

    def summarise(text: str) -> str:
        if interface is None:
            return brain.ask(SUMMARY_PROMPT + text)
        # Same reason as the writer: distillation runs beside the nightly pass,
        # over conversations that settled hours ago.
        return interface.text(
            SUMMARY_PROMPT + text,
            kind=TaskKind.CLASSIFICATION,
            priority=Priority.QUALITY,
        )

    return summarise


LEARNABLE: frozenset[Kind] = frozenset({Kind.FACT, Kind.PROJECT, Kind.DECISION})
"""Which memories are worth turning into a graph, and which are not.

`knowledge.learn` has existed, been tested and been exposed at
`POST /knowledge/learn` since Module 15, and its signature takes a `memory_id`
so a relation can say which memory it came from. Nothing ever called it that
way, so the graph held zero entities while every turn asked it for context.

Extraction is good on facts. Measured against the live model:

    "The eGPU is an ADT-Link UT3G enclosure connected over USB4,
     running an RTX 3080."
        eGPU --contains--> ADT-Link UT3G enclosure
        eGPU --uses------> USB4
        eGPU --runs------> RTX 3080

and bad on the episodic:

    "The user greeted Kai, the local-first personal assistant."
        The user --greeted--> Kai

That second edge is the reason this set exists. It is true, useless, and
permanent - a fact about one moment rather than about the world - and a graph
filled with those is the *"pile of confident guesses with a diagram"* that
`docs/knowledge.md` warns against. An empty graph is better than a noisy one.

So the boundary is drawn on `Kind`, which already carries the distinction:

- **fact** - "something true about the world or the user". Exactly this.
- **project** - ongoing work. A noun with relations.
- **decision** - "chose Qwen over Llama". Relational and durable.
- *preference* - how Kai should behave. That is personality's material, not the
  world's, and it belongs to the growth ladder rather than here.
- *summary* - "a compressed conversation", episodic by definition. This is
  where "the user greeted Kai" comes from.
"""


def _learn_from(knowledge: Any, records: Sequence[Any], extractor: Any) -> int:
    """Turn the memories just kept into relations. Returns how many.

    One conversation's extraction failing must not cost the rest, and must not
    cost the summary that marks the conversation done - so this catches per
    record and reports rather than raising.
    """
    learned = 0
    for record in records:
        if record.kind not in LEARNABLE:
            continue
        try:
            learned += len(
                knowledge.learn(record.content, extractor, memory_id=record.id)
            )
        except Exception:  # noqa: BLE001 - a model call, and not worth a night
            log.exception("could not extract knowledge from memory #%s", record.id)
    return learned


def distil_settled(
    config: MemoryConfig,
    *,
    memory: Memory,
    brain: Brain,
    now: datetime | None = None,
    interface: Interface | None = None,
    knowledge: Any | None = None,
    limit: int = 20,
    idle_seconds: float | None = None,
) -> int:
    """Keep what was worth keeping out of every finished conversation.

    `idle_seconds` overrides how long a conversation must have been quiet - zero
    when a new conversation has just been started, which is the one moment the
    earlier ones are known to be over.

    Returns how many conversations were distilled. Each one gets two writes:
    the memories the model proposed, and then a summary - in that order,
    because the summary is also the mark that says this conversation is done.
    A crash between them leaves the conversation eligible again tomorrow,
    which is the failure mode to want.

    One conversation failing does not stop the rest. The transcript goes to a
    model, and a model can refuse, time out, or return something unparseable
    for one conversation and be perfectly fine for the next.
    """
    if not config.distil_enabled or not memory.automatic_learning_enabled:
        return 0
    # Two callers since Module E - the nightly thread and the scheduler's
    # `consolidate_memory` - and at midnight both can be due. Two passes over
    # one conversation would write two different summaries of it, so the second
    # caller simply finds the work taken and leaves it.
    if not _DISTILLING.acquire(blocking=False):
        log.info("a distillation pass is already running; leaving it to that one")
        return 0
    try:
        return _distil_settled(
            config,
            memory=memory,
            brain=brain,
            now=now,
            interface=interface,
            knowledge=knowledge,
            limit=limit,
            idle_seconds=idle_seconds,
        )
    finally:
        _DISTILLING.release()


_DISTILLING = threading.Lock()


def distilling_brain(
    config: Any, brain: Any, interface: Any, brains: Any
) -> tuple[Any, Any]:
    """The brain and interface a pass should use right now.

    The everyday ones - unless the uncensored model is loaded in their place,
    in which case the pass runs on *that* model, with no interface (which
    would route to the everyday model and swap them). Skipping instead meant
    that with the owner's Uncensored switch left on, nothing was remembered all
    evening (2026-09-30: a boba order told, the page reloaded, forgotten).
    Distilling is summarising and listing facts; the uncensored model does it."""
    if brains is None or not chat_model_displaced(config):
        return brain, interface
    from dataclasses import replace

    from kai.backend.adult import ADULT_CONTEXT

    # Its own window: at the everyday 16384 Ollama reloads it bigger, and the
    # judge beside it spills onto the CPU (seen 2026-10-01).
    generation = replace(
        brains.generation,
        context_tokens=min(brains.generation.context_tokens, ADULT_CONTEXT),
    )
    return brains.for_model(config.brain.adult_model, generation=generation), None


def chat_model_displaced(config: Any) -> bool:
    """Whether the uncensored model is in memory in place of the everyday one.

    Distilling runs on the everyday model. While the owner is in an uncensored
    conversation that model is not loaded, and a pass every half minute would
    swap the two back and forth - ten seconds each way, in the middle of the
    conversation. So the pass waits; the night, or the next quiet minute after
    the everyday model is back, takes it."""
    adult = getattr(config.brain, "adult_model", "")
    if not adult or config.brain.provider != "ollama":
        return False
    from kai.nodes import Runtime
    from kai.nodes.probes import loaded_models

    held = loaded_models(Runtime.OLLAMA, config.brain.base_url, timeout=1.0)
    if held is None:
        return False
    names = {entry["name"] for entry in held}
    return adult in names and config.brain.model not in names


def _distil_settled(
    config: MemoryConfig,
    *,
    memory: Memory,
    brain: Brain,
    now: datetime | None,
    interface: Interface | None,
    knowledge: Any | None,
    limit: int,
    idle_seconds: float | None = None,
) -> int:
    now = now or datetime.now().astimezone()
    if idle_seconds is None:
        idle_seconds = (
            config.distil_idle_seconds
            if config.distil_idle_seconds is not None
            else config.distil_idle_minutes * 60
        )
    cutoff = now - timedelta(seconds=idle_seconds)
    settled = memory.settled(cutoff, limit=limit)
    if not settled:
        return 0

    def learning_enabled() -> bool:
        # Read the persisted switch again after each model call; it may change
        # while inference is running.
        return memory.automatic_learning_enabled

    done = 0
    for conversation in settled:
        if not learning_enabled():
            break
        try:
            kept = memory.distil(
                conversation.id,
                brain.ask,
                limit=config.distil_max,
                continue_if=learning_enabled,
            )
            # A pause may arrive during the model call. Leave the conversation
            # unsettled so it can be processed if the owner resumes later.
            if not learning_enabled():
                break
            # Between the memories and the summary on purpose. The summary is
            # the mark that says this conversation is done, so a crash before
            # it leaves the conversation owed and all three writes run again -
            # which is safe, because `store` collapses duplicate content and a
            # relation is `INSERT OR IGNORE` on (subject, predicate, object).
            if knowledge is not None:
                _learn_from(knowledge, kept, brain.ask)
            memory.summarize(conversation.id, summariser_from(brain, interface))
        except Exception:
            log.exception(
                "could not distil conversation %s; it stays owed", conversation.id
            )
            continue
        done += 1
    if done:
        log.info("distilled %d conversation%s", done, "" if done == 1 else "s")
    return done


def _seconds_until(target: time, now: datetime | None = None) -> float:
    """Seconds from now to the next local occurrence of a time of day."""
    now = now or datetime.now().astimezone()
    nxt = now.replace(hour=target.hour, minute=target.minute, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


def start(
    config: DiaryConfig,
    memory_config: MemoryConfig,
    *,
    diary: Diary,
    memory: Memory,
    brain: Brain,
    personality: Personality,
    interface: Interface | None = None,
    knowledge: Any | None = None,
) -> NightlyStop | None:
    """Run the nightly pass in the background. Returns its stop switch.

    A daemon thread and `Event.wait`, not a scheduler dependency. Two jobs a
    day does not justify a library, and this shape follows `_start_up` in
    `app.py`: nothing in here may take the backend down, so the loop catches
    everything and simply tries again tomorrow.

    Sleeping to a wall-clock time rather than looping on an interval means a
    host that suspends for six hours wakes up and does what it owes, instead of
    drifting six hours later every time it happens.

    The thread starts if *either* job is enabled, and each job checks its own
    switch inside the pass. Gating the thread on the diary alone was correct
    when the diary was the only thing in it, and would now quietly disable
    distillation for anyone who had turned the diary off.
    """
    if not (config.enabled or memory_config.distil_enabled):
        log.info("nothing is scheduled nightly; no background thread started")
        return None
    if not config.enabled:
        log.info("diary is disabled; no entries will be written")
    if not memory_config.distil_enabled:
        log.info("distillation is disabled; conversations will not be read back")

    stop = NightlyStop()
    tonight = partial(
        _pass,
        config=config,
        memory_config=memory_config,
        diary=diary,
        memory=memory,
        brain=brain,
        personality=personality,
        interface=interface,
    )

    def run() -> None:
        # At startup, before the first sleep: a restart is the common way a
        # night gets missed, and the whole point of catch-up is that it does
        # not matter when it runs.
        tonight()
        while not stop.is_set():
            if stop.wait(_seconds_until(config.write_at)):
                return
            tonight()

    stop.thread = threading.Thread(target=run, name="kai-nightly", daemon=True)
    stop.thread.start()
    log.info(
        "the nightly pass runs daily at %s local",
        config.write_at.strftime("%H:%M"),
    )
    return stop


def _pass(
    *,
    config: DiaryConfig,
    memory_config: MemoryConfig,
    diary: Diary,
    memory: Memory,
    brain: Brain,
    personality: Personality,
    interface: Interface | None = None,
    knowledge: Any | None = None,
) -> None:
    """One nightly pass: distil, then write the diary.

    Each half is wrapped separately. A model that cannot summarise one
    conversation should not also cost the day its diary entry, and the diary
    failing should not mean tomorrow re-reads every conversation from today.
    """
    try:
        distil_settled(
            memory_config,
            memory=memory,
            brain=brain,
            interface=interface,
            knowledge=knowledge,
        )
    except Exception:  # pragma: no cover - defensive
        log.exception("distillation failed; those conversations stay owed")
    if not config.enabled:
        return
    try:
        catch_up(
            diary=diary,
            memory=memory,
            brain=brain,
            personality=personality,
            interface=interface,
        )
    except Exception:  # pragma: no cover - defensive
        log.exception("the diary run failed; the day stays owed")


__all__ = [
    "sources_from",
    "writer_from",
    "summariser_from",
    "distil_settled",
    "write_day",
    "catch_up",
    "start",
]
