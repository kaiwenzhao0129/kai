"""The context builder.

Deciding what the model sees. Two things carry the module: that Kai can now say
what it is in the middle of, and that offering fewer tools never quietly becomes
"that tool does not exist".
"""

from __future__ import annotations

import logging

from kai.backend.context import (
    CONDITION_LIMIT,
    CONDITION_PREAMBLE,
    KNOWLEDGE_PREAMBLE,
    MEMORY_PREAMBLE,
    WORKING_PREAMBLE,
    ContextBuilder,
    _terms,
)


def _schema(name: str, description: str) -> dict:
    return {"function": {"name": name, "description": description}}


def test_tool_selection_diagnostics_do_not_log_unmatched_prompt(caplog) -> None:
    prompt = "Synthetic private question without a matching tool"
    schemas = [_schema(f"tool_{index}", "checks device status") for index in range(12)]
    with caplog.at_level(logging.DEBUG, logger="kai.backend.context"):
        selected, _ = ContextBuilder().select_tools(prompt, schemas)
    assert selected
    assert prompt not in caplog.text


REGISTRY = [
    _schema("read_file", "Read a UTF-8 text file inside the allowed paths"),
    _schema("write_file", "Write a UTF-8 text file inside the allowed paths"),
    _schema("list_directory", "List the entries of a directory"),
    _schema("system_status", "Report the host OS, CPU count, load and uptime"),
    _schema("disk_usage", "Report total, used and free space for a filesystem"),
    _schema("search_media", "Find media files in the library matching a query"),
    _schema("identify_duplicate", "List groups of files that look like copies"),
    _schema("docker_ps", "List running containers"),
    _schema("calendar_today", "Summarise today's calendar events"),
]


# -- assembling ---------------------------------------------------------------


def test_a_builder_with_nothing_wired_still_works():
    """Every source is optional; assembly must not require any of them."""
    context, recalled, _ = ContextBuilder().recall("hello")
    assert context is None
    assert recalled == 0


def test_memory_and_knowledge_are_labelled_separately(memory):
    """A memory is something that was said; a relation is something Kai holds
    to be true. Blurring them invites treating a remark as fact."""
    from kai.knowledge import Kind, Knowledge

    memory.store("Venus is noisy at night")
    knowledge = Knowledge.in_memory()
    knowledge.add("Venus", Kind.MACHINE)
    knowledge.relate("Venus", "runs", "Ollama")

    context, recalled, _ = ContextBuilder(memory=memory, knowledge=knowledge).recall(
        "tell me about venus"
    )

    assert MEMORY_PREAMBLE.strip() in context
    assert KNOWLEDGE_PREAMBLE.strip() in context
    assert recalled >= 1
    knowledge.close()


# -- working memory ------------------------------------------------------------


def test_kai_can_say_what_it_is_in_the_middle_of(planner):
    """The gap the module was written for: a run could sit awaiting approval
    while the model, asked "what were we doing", had no idea."""
    planner.create("tidy the media library", ["find duplicates", "remove them"])
    working = ContextBuilder(planner=planner).working()

    assert "tidy the media library" in working
    assert "find duplicates" in working, "and what comes next"


def test_a_run_waiting_on_a_person_is_surfaced():
    from kai.orchestrator import Runs

    runs = Runs.in_memory()
    run = runs.start("clean up downloads", plan_id=1, trace="run:x")
    runs.queue(
        run.id,
        [
            {
                "tool": "write_file",
                "permission": "write",
                "summary": "s",
                "token": "t",
                "arguments": {},
            }
        ],
    )

    working = ContextBuilder(runs=runs).working()
    assert "clean up downloads" in working
    assert "waiting for you to approve" in working
    runs.close()


def test_working_memory_reaches_the_context_block(planner):
    planner.create("prepare for the move", ["book a van"])
    context, _, _ = ContextBuilder(planner=planner).recall("what were we doing?")
    assert WORKING_PREAMBLE.strip() in context
    assert "prepare for the move" in context


def test_nothing_in_progress_says_nothing():
    assert ContextBuilder().working() == ""


# -- Kai's own condition --------------------------------------------------------
#
# The gap `specs/phase-5.md` §8 measured: on 2026-09-14 the eGPU dropped off the
# bus, the checks failed every thirty minutes for thirty hours, and Kai answered
# questions throughout with no idea anything was wrong. `/console` knew. The
# model was never told.


def _recorder():
    from kai.observability import Recorder

    return Recorder.in_memory(node="venus")


def _failing(recorder, name: str, observed: str = "o", n: int = 1) -> None:
    from kai.observability import Verdict

    store = recorder._store  # noqa: SLF001
    for _ in range(n):
        store.add_check(
            name=name,
            verdict=Verdict.FAIL,
            expected="e",
            observed=observed,
            duration_ms=1.0,
        )


def test_a_healthy_kai_adds_nothing_to_the_block():
    """The ordinary case must cost nothing. A preamble on every turn to cover
    the rare turn where something is broken is a tax on every conversation."""
    from kai.observability import Verdict

    recorder = _recorder()
    store = recorder._store  # noqa: SLF001
    store.add_check(
        name="brain-answers",
        verdict=Verdict.PASS,
        expected="e",
        observed="o",
        duration_ms=1.0,
    )
    try:
        context, _, degraded = ContextBuilder(recorder=recorder).recall("hello")
    finally:
        recorder.close()

    assert context is None
    assert degraded == ()


def test_a_failing_check_reaches_the_turn():
    recorder = _recorder()
    _failing(
        recorder,
        "backup-recent",
        "/srv/ai/backups does not exist - is the backup disk mounted?",
    )
    try:
        context, _, _ = ContextBuilder(recorder=recorder).recall("how are you?")
    finally:
        recorder.close()

    assert context is not None
    assert CONDITION_PREAMBLE in context
    assert "backup-recent is failing" in context
    assert "is the backup disk mounted?" in context


def test_the_feeling_comes_first_and_the_condition_second():
    """Order is not cosmetic here either. A mood colours how the rest is read;
    what Kai cannot currently do changes what the rest is worth."""
    from kai.personality.mood import Mood

    recorder = _recorder()
    _failing(recorder, "brain-answers")
    mood = Mood()
    mood.felt("relaxed")
    try:
        context, _, _ = ContextBuilder(recorder=recorder, mood=mood).recall("hi")
    finally:
        recorder.close()

    assert context is not None
    assert context.index("relaxed") < context.index(CONDITION_PREAMBLE)


def test_a_broken_machine_is_summarised_rather_than_listed():
    """Three is a broken machine; ten is the same machine at greater length.
    `read_own_condition` has the rest."""
    recorder = _recorder()
    for i in range(CONDITION_LIMIT + 2):
        _failing(recorder, f"check-{i}")
    try:
        context, _, _ = ContextBuilder(recorder=recorder).recall("hi")
    finally:
        recorder.close()

    assert context is not None
    assert context.count("is failing") == CONDITION_LIMIT
    assert "other check(s) not passing" in context


def test_a_recorder_that_cannot_be_read_degrades_one_source():
    """Module 30's argument: Kai's ability to answer must not depend on its
    ability to introspect."""

    class Broken:
        def condition(self):
            raise RuntimeError("the store is gone")

    context, _, degraded = ContextBuilder(recorder=Broken()).recall("hello")

    assert context is None
    assert degraded == ("condition",)


# -- tool selection ------------------------------------------------------------


def test_a_small_registry_is_offered_whole():
    """Choosing among five saves a little and introduces a way for Kai to be
    unable to do something it can do."""
    small = REGISTRY[:5]
    kept, withheld = ContextBuilder().select_tools("anything at all", small)
    assert kept == small
    assert withheld == ()


def test_a_large_registry_is_narrowed():
    kept, withheld = ContextBuilder().select_tools(
        "how much disk space is left", REGISTRY
    )
    assert [k["function"]["name"] for k in kept] == ["disk_usage"]
    assert "docker_ps" in withheld


def test_plurals_match_singulars():
    """`files` must find `read_file`, or the orchestrator's own flow breaks."""
    assert "file" in _terms("summarise the files")
    kept, _ = ContextBuilder().select_tools(
        "summarise the files in my notes directory", REGISTRY
    )
    assert "read_file" in {k["function"]["name"] for k in kept}


def test_an_unmatched_prompt_falls_back_to_everything():
    """Offering nothing tells the model it has no tools, which is a different
    and worse claim than offering it a general set."""
    kept, _ = ContextBuilder().select_tools("tell me a joke", REGISTRY)
    assert len(kept) == len(REGISTRY)


def test_what_was_withheld_is_reported():
    """A model never told a tool exists does not try to use it, and nothing
    else would show that selection was why Kai did not do something."""
    _, withheld = ContextBuilder().select_tools("how much disk space is left", REGISTRY)
    assert set(withheld) == {s["function"]["name"] for s in REGISTRY} - {"disk_usage"}


def test_selection_is_capped():
    many = REGISTRY + [
        _schema(f"file_tool_{i}", "does something with a file") for i in range(20)
    ]
    kept, _ = ContextBuilder(max_tools=4).select_tools("work with a file", many)
    assert len(kept) == 4


def test_selection_saves_real_tokens():
    """The reason the module exists. Schemas are re-sent on every iteration of
    an agent loop, not once per request."""
    from kai.brain.budget import estimate_tools

    kept, _ = ContextBuilder().select_tools("how much disk space is left", REGISTRY)
    assert estimate_tools(kept) < estimate_tools(REGISTRY) / 3


# -- the agent loop ------------------------------------------------------------


def test_the_agent_loop_offers_everything_by_default(config, enabled_tools, tmp_path):
    """Every caller before Module 14 passed no selection, and still works."""
    from collections.abc import Sequence

    from kai.backend.agent import run as agent_run
    from kai.brain import Brain
    from kai.brain.messages import Completion, Message

    class Adapter:
        name = model = "scripted"

        def __init__(self):
            self.offered = []

        def complete(self, messages: Sequence[Message], tools: Sequence[dict] = ()):
            self.offered = list(tools)
            return Completion(text="done", model=self.model)

        def available(self):
            return True

        def list_models(self):
            return [self.model]

    adapter = Adapter()
    outcome = agent_run(
        Brain(adapter, system_prompt="x"),
        enabled_tools,
        [Message(role="user", content="anything")],
    )
    assert len(adapter.offered) == len(enabled_tools.list())
    assert outcome.withheld == ()


# -- and what failed on this turn ----------------------------------------------
#
# This module argued the case for the client and then told only the client: "an
# answer quietly missing its memory looks exactly like an answer from a system
# with nothing to remember". The model was the participant that could not tell
# the difference, and it is the one composing "I don't remember anything".


def test_a_source_that_could_not_be_read_is_said_out_loud():
    class BrokenMemory:
        def context_for(self, prompt, limit=5):
            raise RuntimeError("the database is gone")

        def recall(self, **criteria):
            raise RuntimeError("the database is gone")

    block, _, degraded = ContextBuilder(memory=BrokenMemory()).recall("what do I like?")

    assert "memory" in degraded
    assert block is not None
    assert "could not read" in block
    assert "memory" in block


def test_the_model_is_told_which_source_failed():
    """Which one changes what the answer is missing, so they are named."""

    class BrokenKnowledge:
        def context_for(self, prompt):
            raise RuntimeError("no graph")

    block, _, _ = ContextBuilder(knowledge=BrokenKnowledge()).recall("the eGPU")

    assert block is not None
    assert "knowledge" in block


def test_a_working_turn_says_nothing_about_degradation():
    block, _, degraded = ContextBuilder().recall("hello")

    assert degraded == ()
    assert block is None
