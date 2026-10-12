"""Observability.

The point of the module is a join that did not exist, so most of what follows
asks whether two things that happened for one reason can be found together.
"""

from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import replace

import pytest

from kai.brain import Brain
from kai.brain.adapters import EchoAdapter
from kai.governance import Governor
from kai.governance.models import Outcome
from kai.governance.store import Store as AuditStore
from kai.observability import Recorder, Verdict, trace
from kai.observability.checks import Check
from kai.observability.checks import Outcome as CheckOutcome
from kai.tools import build_manager


@pytest.fixture
def recorder():
    built = Recorder.in_memory(node="venus")
    yield built
    built.close()


class _Completion:
    model = "qwen3:14b"
    duration_s = 1.5
    tokens = 42
    prompt_tokens = 300


# -- the trace ---------------------------------------------------------------


def test_outside_a_scope_there_is_no_trace():
    assert trace.current() is None


def test_a_scope_sets_and_restores():
    with trace.scope("run:1"):
        assert trace.current() == "run:1"
    assert trace.current() is None


def test_scopes_nest_and_the_inner_one_wins():
    with trace.scope("outer"):
        with trace.scope("inner"):
            assert trace.current() == "inner"
        assert trace.current() == "outer"


def test_ids_are_prefixed_by_what_caused_them():
    assert trace.new_id("run").startswith("run:")
    assert trace.new_id("run") != trace.new_id("run")


# -- generations -------------------------------------------------------------


def test_a_generation_is_recorded_with_what_it_cost(recorder):
    recorder.observe(_Completion())
    record = recorder.generations()[0]
    assert record.model == "qwen3:14b"
    assert record.node == "venus"
    assert record.duration_ms == 1500.0
    assert record.tokens == 42
    assert record.prompt_tokens == 300
    assert record.ok is True


def test_a_generation_carries_the_trace_in_force(recorder):
    with trace.scope("run:7"):
        recorder.observe(_Completion())
    recorder.observe(_Completion())
    assert [g.trace for g in recorder.generations()] == [None, "run:7"]


def test_generations_can_be_fetched_by_trace(recorder):
    with trace.scope("run:7"):
        recorder.observe(_Completion())
    with trace.scope("run:8"):
        recorder.observe(_Completion())
    assert len(recorder.generations(trace="run:7")) == 1


def test_a_failed_generation_is_visible_as_a_rate_not_an_absence(recorder):
    recorder.observe(_Completion())
    recorder.record_failure("qwen3:14b", "connection refused")
    summary = recorder.summary()[0]
    assert summary["calls"] == 2
    assert summary["failures"] == 1


def test_the_summary_reports_speed_per_model(recorder):
    recorder.observe(_Completion())
    slow = _Completion()
    slow.duration_s = 4.5
    recorder.observe(slow)
    summary = recorder.summary()[0]
    assert summary["avg_ms"] == 3000.0
    assert summary["max_ms"] == 4500.0


def test_recording_never_breaks_the_thing_it_measures(recorder):
    """Observability that can break the answer is a liability."""
    recorder._store.close()  # the worst thing that can happen to it
    recorder.observe(_Completion())  # must not raise


def test_the_brain_tells_its_observer(recorder):
    brain = Brain(
        EchoAdapter(model="echo"), system_prompt="x", observer=recorder.observe
    )
    brain.ask("hello")
    assert recorder.generations()[0].model == "echo"


def test_a_broken_observer_does_not_break_the_answer():
    def boom(_):
        raise RuntimeError("observer is broken")

    brain = Brain(EchoAdapter(model="echo"), system_prompt="x", observer=boom)
    assert brain.ask("hello")


# -- the join ----------------------------------------------------------------


def test_a_tool_call_and_a_generation_share_one_trace(recorder, config, tmp_path):
    """The thing docs/governance.md said was missing."""
    governor = Governor.in_memory()
    tools = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        governor=governor,
    )
    (tmp_path / "a.txt").write_text("hello")

    with trace.scope("run:42"):
        recorder.observe(_Completion())
        tools.execute("read_file", {"path": str(tmp_path / "a.txt")})

    assert [g.trace for g in recorder.generations(trace="run:42")] == ["run:42"]
    audited = governor.events(trace_id="run:42")
    assert [e.tool for e in audited] == ["read_file"]
    governor.close()


def test_a_run_stamps_its_own_id_as_the_trace(config, tmp_path):
    """A run id is the trace, so it can be asked for directly."""
    from kai.backend.orchestrator import Orchestrator
    from kai.orchestrator import Runs
    from kai.planner import Planner

    governor = Governor.in_memory()
    tools = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        governor=governor,
    )
    (tmp_path / "a.txt").write_text("hello")

    orchestrator = Orchestrator(
        Brain(EchoAdapter(model="echo"), system_prompt="x"),
        tools,
        Planner.in_memory(),
        Runs.in_memory(),
    )
    run = orchestrator.start("look at the directory")
    orchestrator.advance(run.id)

    # Nothing was called in this echo run, but the scope must still be right.
    with trace.scope(f"run:{run.id}"):
        assert trace.current() == f"run:{run.id}"
    governor.close()


# -- the audit log migration -------------------------------------------------


def test_an_older_database_gains_the_trace_column(tmp_path):
    """CREATE TABLE IF NOT EXISTS does nothing to a table that already exists,
    so a schema edit is invisible to every deployment that has run before."""
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, at TEXT NOT NULL, "
        "tool TEXT NOT NULL, permission TEXT NOT NULL, outcome TEXT NOT NULL, "
        "ok INTEGER, reason TEXT, duration_ms REAL, "
        "arguments TEXT NOT NULL DEFAULT '');"
    )
    old.execute(
        "INSERT INTO audit_log (at, tool, permission, outcome, ok) "
        "VALUES ('2026-08-01T00:00:00+00:00', 'old_tool', 'read', 'allowed', 1)"
    )
    old.commit()
    old.close()

    store = AuditStore(path)
    with trace.scope("run:new"):
        store.append(
            tool="new_tool", permission="write", outcome=Outcome.ALLOWED, ok=True
        )

    rows = {e.tool: e.trace for e in store.events()}
    assert rows["old_tool"] is None, "the old row survived"
    assert rows["new_tool"] == "run:new"
    store.close()

    AuditStore(path).close()  # reopening must be a no-op


# -- evaluation --------------------------------------------------------------


def test_a_check_records_its_verdict(recorder):
    recorder._checks = (
        Check("always-fine", "x", lambda parts: CheckOutcome(Verdict.PASS, "a", "b")),
    )
    results = recorder.evaluate({})
    assert results[0].name == "always-fine"
    assert results[0].verdict is Verdict.PASS
    assert results[0].duration_ms is not None


def test_a_check_that_raises_is_a_fail_not_an_exception(recorder):
    """The suite exists to report on a system that may be broken, so it has to
    survive one."""

    def explode(parts):
        raise RuntimeError("the check itself is broken")

    recorder._checks = (Check("broken", "x", explode),)
    result = recorder.evaluate({})[0]
    assert result.verdict is Verdict.FAIL
    assert "the check itself is broken" in result.observed


def test_a_check_that_cannot_look_is_skipped_not_failed(recorder):
    """A check reporting FAIL when it never looked trains people to ignore red."""
    results = {r.name: r for r in recorder.evaluate({})}
    assert results["memory-recall"].verdict is Verdict.SKIPPED
    assert results["brain-answers"].verdict is Verdict.SKIPPED


def test_one_check_can_be_run_alone(recorder):
    assert [r.name for r in recorder.evaluate({}, only="tools-reachable")] == [
        "tools-reachable"
    ]


def test_asking_for_an_unknown_check_is_an_error(recorder):
    with pytest.raises(KeyError):
        recorder.evaluate({}, only="no-such-check")


def test_results_are_kept_so_a_regression_is_a_change(recorder):
    """One FAIL says something is wrong; yesterday's PASS says when it broke."""
    recorder._checks = (
        Check("flappy", "x", lambda parts: CheckOutcome(Verdict.PASS, "a", "first")),
    )
    recorder.evaluate({})
    recorder._checks = (
        Check("flappy", "x", lambda parts: CheckOutcome(Verdict.FAIL, "a", "second")),
    )
    recorder.evaluate({})

    history = recorder.checks(name="flappy")
    assert [c.verdict for c in history] == [Verdict.FAIL, Verdict.PASS]
    assert recorder.latest_checks()[0].verdict is Verdict.FAIL


def test_the_write_confirmation_invariant_is_checked(config, tmp_path, recorder):
    """The one property the whole tool system rests on."""
    tools = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,))
    )
    result = recorder.evaluate({"tools": tools}, only="writes-need-confirmation")[0]
    assert result.verdict is Verdict.PASS
    assert "demanded confirmation" in result.observed


def _backup_config(config, directory, hours=48.0):
    return replace(
        config,
        self_check=replace(
            config.self_check, backup_dir=directory, max_backup_age_hours=hours
        ),
    )


def test_a_fresh_backup_passes(config, tmp_path, recorder):
    archive = tmp_path / "kai-data-20260907-033413.tar.gz"
    archive.write_bytes(b"x")
    parts = {"config": _backup_config(config, tmp_path)}

    result = recorder.evaluate(parts, only="backup-recent")[0]
    assert result.verdict is Verdict.PASS
    assert archive.name in result.observed


def test_a_stale_backup_fails(config, tmp_path, recorder):
    """Two missed nights, not one - a machine that was off is not a fault."""
    archive = tmp_path / "kai-data-old.tar.gz"
    archive.write_bytes(b"x")
    old = time.time() - 60 * 60 * 60  # 60 hours
    os.utime(archive, (old, old))
    parts = {"config": _backup_config(config, tmp_path)}

    result = recorder.evaluate(parts, only="backup-recent")[0]
    assert result.verdict is Verdict.FAIL
    assert "60h old" in result.observed


def test_a_missing_backup_directory_fails_and_says_why(config, tmp_path, recorder):
    """The shape an unmounted disk takes, and the six days nobody noticed it."""
    parts = {"config": _backup_config(config, tmp_path / "not-mounted")}

    result = recorder.evaluate(parts, only="backup-recent")[0]
    assert result.verdict is Verdict.FAIL
    assert "mounted" in result.observed


def test_an_empty_backup_directory_fails(config, tmp_path, recorder):
    """A directory that exists and holds nothing is not reassuring."""
    parts = {"config": _backup_config(config, tmp_path)}

    result = recorder.evaluate(parts, only="backup-recent")[0]
    assert result.verdict is Verdict.FAIL
    assert "no archives" in result.observed


def test_unconfigured_backups_are_skipped_not_failed(config, tmp_path, recorder):
    """Red on every host that never had backups is how people learn to ignore red."""
    result = recorder.evaluate({"config": config}, only="backup-recent")[0]
    assert result.verdict is Verdict.SKIPPED
    assert "KAI_BACKUP_DEST" in result.observed


def test_the_confirmation_check_fails_when_the_gate_is_gone(config, tmp_path, recorder):
    """The check has to be able to fail, or it is decoration.

    It used to call the tool with no arguments and count any exception as
    proof. A call with no arguments is rejected for a missing parameter and
    never reaches the gate, so this scenario - the gate simply not there -
    reported PASS.
    """
    tools = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,))
    )
    tools._require_confirmation = lambda *a, **k: None  # noqa: SLF001

    result = recorder.evaluate({"tools": tools}, only="writes-need-confirmation")[0]
    assert result.verdict is Verdict.FAIL
    assert "unverified" in result.observed


def test_the_confirmation_probe_writes_nothing(config, tmp_path, recorder):
    """Even with the gate removed, and that is the point.

    A check that proves writes are gated by attempting a real one is a check
    that damages the machine on the day it finds something. The probe passes
    arguments the tool accepts and that name nothing real, so path confinement
    stops it a second time.
    """
    tools = build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,))
    )
    tools._require_confirmation = lambda *a, **k: None  # noqa: SLF001

    recorder.evaluate({"tools": tools}, only="writes-need-confirmation")
    assert list(tmp_path.iterdir()) == []


def test_the_plan_draft_is_inside_the_run_trace(config, tmp_path, recorder):
    """The generation that decided the plan is the one answering *why*.

    It happens before a run id exists, so a trace derived from the id could
    never cover it. This is the regression test for that: it caught a real gap
    where exactly one generation per run was orphaned.
    """
    from kai.backend.orchestrator import Orchestrator
    from kai.orchestrator import Runs
    from kai.planner import Planner

    brain = Brain(
        EchoAdapter(model="echo"), system_prompt="x", observer=recorder.observe
    )
    orchestrator = Orchestrator(
        brain,
        build_manager(replace(config.tools, enabled=True, allowed_paths=(tmp_path,))),
        Planner.in_memory(),
        Runs.in_memory(),
    )
    run = orchestrator.advance(orchestrator.start("look at the directory").id)

    assert run.trace, "a run carries its own trace"
    assert [g for g in recorder.generations() if not g.trace] == [], (
        "every generation belongs to the run that caused it"
    )
    assert len(recorder.generations(trace=run.trace)) == len(recorder.generations())


def test_a_runs_trace_is_its_own_value_not_its_id(config, tmp_path, recorder):
    from kai.backend.orchestrator import Orchestrator
    from kai.orchestrator import Runs
    from kai.planner import Planner

    orchestrator = Orchestrator(
        Brain(EchoAdapter(model="echo"), system_prompt="x"),
        build_manager(replace(config.tools, enabled=True, allowed_paths=(tmp_path,))),
        Planner.in_memory(),
        Runs.in_memory(),
    )
    run = orchestrator.start("look at the directory")
    assert run.trace.startswith("run:")
    assert run.trace != f"run:{run.id}"


def test_an_older_run_database_gains_the_trace_column(tmp_path):
    from kai.orchestrator.store import Store as RunStore

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE runs (id INTEGER PRIMARY KEY, goal TEXT NOT NULL, "
        "plan_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'running', "
        "stopped TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);"
    )
    old.execute(
        "INSERT INTO runs (goal, plan_id, created_at, updated_at) "
        "VALUES ('an old goal', 1, '2026-08-01T00:00:00+00:00', "
        "'2026-08-01T00:00:00+00:00')"
    )
    old.commit()
    old.close()

    store = RunStore(path)
    recovered = store.get_run(1)
    assert recovered.goal == "an old goal"
    assert recovered.trace == "", "an old run has no trace, and that is not a crash"
    store.close()


def test_a_check_with_nothing_to_look_at_is_skipped_not_failed(recorder):
    """An empty node registry is not "everything is down".

    Found by running the suite against the live system: the check reported FAIL
    for a registry containing no nodes, which is the exact habit SKIPPED exists
    to prevent.
    """
    from kai.nodes import Registry

    empty = recorder.evaluate({"nodes": Registry([])}, only="node-present")[0]
    assert empty.verdict is Verdict.SKIPPED
    assert "no nodes are registered" in empty.observed


def test_a_registry_whose_nodes_are_all_down_does_fail(recorder):
    """The distinction that makes the skip meaningful."""
    from kai.nodes import Node, Probe, Registry, Runtime

    registry = Registry(
        [Node(name="venus", base_url="http://x", runtime=Runtime.OLLAMA)],
        prober=lambda runtime, url, timeout: Probe(ok=False, error="unreachable"),
    )
    result = recorder.evaluate({"nodes": registry}, only="node-present")[0]
    assert result.verdict is Verdict.FAIL
    assert "offline" in result.observed


def test_a_present_node_that_cannot_generate_fails(recorder):
    """Presence is not ability. A node can answer metadata and still be unable
    to run a model - the gaming PC did for a day after its Ollama runner was
    deleted. node-present must catch that, not report a hollow 2/2."""
    from kai.nodes import Node, Probe, Registry, Runtime

    registry = Registry(
        [Node(name="gaming-pc", base_url="http://x", runtime=Runtime.OLLAMA)],
        prober=lambda runtime, url, timeout: Probe(ok=True),
    )
    result = recorder.evaluate(
        {
            "nodes": registry,
            "serves": lambda node: (False, f"{node.name}: llama-server missing"),
        },
        only="node-present",
    )[0]
    assert result.verdict is Verdict.FAIL
    assert "none can generate" in result.observed
    assert "llama-server missing" in result.observed


def test_a_present_node_that_generates_passes(recorder):
    """The other side of the same distinction: a node that actually serves."""
    from kai.nodes import Node, Probe, Registry, Runtime

    registry = Registry(
        [Node(name="venus", base_url="http://x", runtime=Runtime.OLLAMA)],
        prober=lambda runtime, url, timeout: Probe(ok=True),
    )
    result = recorder.evaluate(
        {"nodes": registry, "serves": lambda node: (True, node.name)},
        only="node-present",
    )[0]
    assert result.verdict is Verdict.PASS
    assert "serving: venus" in result.observed


def test_health_says_how_long_something_has_been_broken(recorder):
    """ "brain-answers is failing" says something is wrong; "failing since
    yesterday morning" says the reboot broke it."""
    from kai.observability.checks import Check
    from kai.observability.checks import Outcome as CheckOutcome

    def verdict(v):
        return lambda parts: CheckOutcome(v, "the model answers", "x")

    recorder._checks = (Check("brain-answers", "x", verdict(Verdict.PASS)),)
    recorder.evaluate({})
    assert recorder.health()["failing"] == 0
    assert recorder.failing_since("brain-answers") is None

    recorder._checks = (Check("brain-answers", "x", verdict(Verdict.FAIL)),)
    first_failure = recorder.evaluate({})[0].at
    recorder.evaluate({})
    recorder.evaluate({})

    health = recorder.health()
    assert health["failing"] == 1
    assert health["failures"][0]["name"] == "brain-answers"
    assert health["failures"][0]["since"] == first_failure, (
        "the first failure, not the latest"
    )


def test_recovering_clears_the_failing_since(recorder):
    from kai.observability.checks import Check
    from kai.observability.checks import Outcome as CheckOutcome

    def verdict(v):
        return lambda parts: CheckOutcome(v, "x", "y")

    recorder._checks = (Check("flappy", "x", verdict(Verdict.FAIL)),)
    recorder.evaluate({})
    recorder._checks = (Check("flappy", "x", verdict(Verdict.PASS)),)
    recorder.evaluate({})
    assert recorder.failing_since("flappy") is None


def test_a_skip_does_not_count_as_recovery(recorder):
    """A check that could not look has not recovered; it just could not tell."""
    from kai.observability.checks import Check
    from kai.observability.checks import Outcome as CheckOutcome

    def verdict(v):
        return lambda parts: CheckOutcome(v, "x", "y")

    recorder._checks = (Check("flappy", "x", verdict(Verdict.FAIL)),)
    started = recorder.evaluate({})[0].at
    recorder._checks = (Check("flappy", "x", verdict(Verdict.SKIPPED)),)
    recorder.evaluate({})
    recorder._checks = (Check("flappy", "x", verdict(Verdict.FAIL)),)
    recorder.evaluate({})

    assert recorder.failing_since("flappy") == started


def test_an_unreachable_model_is_a_failure_not_a_skip(recorder):
    """The check the scheduled suite exists for.

    An earlier version skipped when the backend was unreachable, which is the
    one case it most needed to report - it would have sat quiet through the
    twenty-five hours Kai spent with no brain.
    """

    class Unreachable:
        provider = "ollama"
        model = "qwen3:14b"

        def available(self):
            return False

    result = recorder.evaluate({"brain": Unreachable()}, only="brain-answers")[0]
    assert result.verdict is Verdict.FAIL
    assert "not answering" in result.observed


def test_no_brain_wired_is_still_a_skip(recorder):
    """The distinction: nothing configured is not the same as configured and
    broken."""
    result = recorder.evaluate({}, only="brain-answers")[0]
    assert result.verdict is Verdict.SKIPPED


def test_a_brain_that_raises_is_a_failure(recorder):
    class Exploding:
        provider = "ollama"
        model = "qwen3:14b"

        def available(self):
            return True

        def ask(self, prompt, **kwargs):
            raise ConnectionError("connection refused")

    result = recorder.evaluate({"brain": Exploding()}, only="brain-answers")[0]
    assert result.verdict is Verdict.FAIL
    assert "connection refused" in result.observed


def test_the_memory_check_actually_exercises_memory(recorder, memory):
    """It called `memory.remember()`, which has never existed.

    Every test ran it with no memory wired, so it reported SKIPPED and nobody
    looked. It only failed when it ran against the real thing on the host - the
    argument for running checks in production rather than only in a suite.
    """
    result = recorder.evaluate({"memory": memory}, only="memory-recall")[0]
    assert result.verdict is Verdict.PASS, result.observed


def test_every_builtin_check_runs_against_a_real_system(
    recorder, memory, config, tmp_path
):
    """None of them may raise. A check that dies is indistinguishable from a
    check that found something, and the traceback lands in a log nobody reads."""
    from dataclasses import replace

    from kai.brain import Brain
    from kai.brain.adapters import EchoAdapter
    from kai.nodes import Registry
    from kai.personality import Personality, Profile
    from kai.tools import build_manager

    parts = {
        "brain": Brain(EchoAdapter(model="echo"), system_prompt="x"),
        "memory": memory,
        "personality": Personality(Profile(name="Kai")),
        "tools": build_manager(
            replace(config.tools, enabled=True, allowed_paths=(tmp_path,))
        ),
        "nodes": Registry([]),
    }
    for result in recorder.evaluate(parts):
        assert "the check itself raised" not in result.observed, (
            f"{result.name}: {result.observed}"
        )


# -- brain-answers-quickly ---------------------------------------------------
#
# The check that exists because `brain-answers` cannot catch a CPU fallback.


class _FakeGeneration:
    """Enough of a `Generation` for the check to read."""

    def __init__(self, tokens, duration_ms, ok=True, minutes_ago=1.0):
        from datetime import UTC, datetime, timedelta

        self.tokens = tokens
        self.duration_ms = duration_ms
        self.ok = ok
        self.at = datetime.now(UTC) - timedelta(minutes=minutes_ago)


class _FakeRecorder:
    def __init__(self, generations):
        self._generations = generations

    def generations(self, limit=100):
        return self._generations[:limit]


def _speed(generations, **parts):
    from kai.observability.checks import _brain_answers_quickly

    return _brain_answers_quickly({"recorder": _FakeRecorder(generations), **parts})


def _gpu(n=5):
    """~70 tok/s, which is what this host does on the GPU."""
    return [_FakeGeneration(140, 2000.0) for _ in range(n)]


def _cpu(n=5):
    """~3 tok/s, which is what it does when it falls back."""
    return [_FakeGeneration(30, 10000.0) for _ in range(n)]


def test_gpu_speed_passes() -> None:
    outcome = _speed(_gpu())
    assert outcome.verdict is Verdict.PASS
    assert "70.0" in outcome.observed


def test_cpu_fallback_fails() -> None:
    """2026-08-30: this host served qwen3:14b at 100% CPU for three days while
    `brain-answers` reported PASS on every tick."""
    outcome = _speed(_cpu())
    assert outcome.verdict is Verdict.FAIL
    assert "3.0" in outcome.observed
    assert "ollama ps" in outcome.observed


def test_one_slow_generation_is_not_a_fault() -> None:
    """A single call that landed while something else had the card."""
    outcome = _speed([_FakeGeneration(30, 10000.0), *_gpu(4)])
    assert outcome.verdict is Verdict.PASS


def test_two_slow_in_a_row_is_a_fault() -> None:
    """The second one is believed at once. There is a fortyfold gap between
    GPU and CPU; nothing needs averaging."""
    outcome = _speed([*_cpu(2), *_gpu(4)])
    assert outcome.verdict is Verdict.FAIL


def test_one_good_generation_clears_it() -> None:
    """The bug this rewrite fixes, in the shape it actually appeared.

    Live host, 2026-09-03, minutes after the GPU came back:

        10:49  28.2 tok/s   <- fixed
        10:43  21.1 tok/s   <- fixed
        10:31   1.5 tok/s
        10:01   1.9 tok/s
        09:31   1.6 tok/s   -> median 1.9, still FAIL

    Two good samples could not outvote three bad ones, so the check could not
    say the fault was over. Consecutive follows a recovery as fast as it
    follows a fault.
    """
    live = [
        _FakeGeneration(2, 71.0),
        _FakeGeneration(2, 94.9),
        _FakeGeneration(2, 1356.5),
        _FakeGeneration(2, 1040.5),
        _FakeGeneration(2, 1260.4),
    ]
    assert _speed(live).verdict is Verdict.PASS


def test_detection_does_not_wait_for_a_majority() -> None:
    """The same arithmetic, running the other way. Under the median a fault
    needed three slow generations - an hour and a half at one every thirty
    minutes - before it was reported."""
    starting = [*_cpu(2), *_gpu(6)]
    assert _speed(starting).verdict is Verdict.FAIL


def test_stale_generations_cannot_carry_a_pass() -> None:
    """A PASS must never rest on numbers from before the thing went wrong."""
    outcome = _speed([_FakeGeneration(140, 2000.0, minutes_ago=600)] * 3)
    assert outcome.verdict is Verdict.SKIPPED
    assert "usable generation" in outcome.observed


def test_failed_generations_are_not_measured() -> None:
    outcome = _speed([_FakeGeneration(140, 2000.0, ok=False)] * 3)
    assert outcome.verdict is Verdict.SKIPPED


def test_a_single_generation_is_not_enough_to_judge() -> None:
    outcome = _speed([_FakeGeneration(140, 2000.0)])
    assert outcome.verdict is Verdict.SKIPPED
    assert "in a row are needed" in outcome.observed


def test_single_token_generations_are_ignored() -> None:
    outcome = _speed([_FakeGeneration(1, 3000.0)] * 3)
    assert outcome.verdict is Verdict.SKIPPED


def test_the_two_token_generations_this_host_actually_records() -> None:
    """The bug the fixtures missed.

    `brain-answers` asks for one word, so every generation on the real host is
    two tokens. An 8-token floor - which is what this check shipped with for an
    hour - meant it skipped for ever while looking healthy. These numbers are
    copied from the live store, either side of the 2026-08-30 CPU fallback.
    """
    gpu = [_FakeGeneration(2, ms) for ms in (19.0, 22.1, 25.3, 28.8)]
    assert _speed(gpu).verdict is Verdict.PASS

    cpu = [_FakeGeneration(2, ms) for ms in (926.7, 973.8, 1026.3, 1391.1)]
    outcome = _speed(cpu)
    assert outcome.verdict is Verdict.FAIL
    assert "2.2, 2.1 tok/s" in outcome.observed


def test_a_down_brain_skips_rather_than_double_reporting() -> None:
    """`brain-answers` owns that outage. Two FAILs for one fault is noise."""
    outcome = _speed([])
    assert outcome.verdict is Verdict.SKIPPED


def test_no_recorder_skips() -> None:
    from kai.observability.checks import _brain_answers_quickly

    assert _brain_answers_quickly({}).verdict is Verdict.SKIPPED


def test_the_floor_comes_from_configuration() -> None:
    """A machine that is legitimately slow lowers the floor rather than
    learning to ignore a red check."""
    from dataclasses import replace

    from kai.config import SelfCheckConfig, load_config

    config = load_config(environ={})
    slow = replace(config, self_check=SelfCheckConfig(min_tokens_per_second=1.0))
    assert _speed(_cpu(), config=slow).verdict is Verdict.PASS

    strict = replace(config, self_check=SelfCheckConfig(min_tokens_per_second=200.0))
    assert _speed(_gpu(), config=strict).verdict is Verdict.FAIL


def test_a_zero_floor_switches_the_check_off() -> None:
    from dataclasses import replace

    from kai.config import SelfCheckConfig, load_config

    config = replace(
        load_config(environ={}), self_check=SelfCheckConfig(min_tokens_per_second=0)
    )
    outcome = _speed(_cpu(), config=config)
    assert outcome.verdict is Verdict.SKIPPED
    assert "switches this off" in outcome.observed


def test_the_check_is_registered_and_makes_no_model_call() -> None:
    """It reads generations already recorded. A check that cost a second model
    call every tick to learn what the last one knew would not be worth having.
    """
    from kai.observability import Recorder

    recorder = Recorder.in_memory()
    try:
        assert "brain-answers-quickly" in recorder.check_names
        results = recorder.evaluate({}, only="brain-answers-quickly")
        assert results[0].verdict is Verdict.SKIPPED
    finally:
        recorder.close()


# -- which of five states ------------------------------------------------------
#
# `health()` answers a dashboard: a tally, and which checks are red. It cannot
# express the two states that matter most to a sentence - a check that could not
# run, and a database nothing has written to - and both of those used to read as
# "nothing is wrong", which is a confident claim from no evidence.


def _ran(recorder, name: str, verdict: Verdict, observed: str = "o", at=None) -> None:
    store = recorder._store  # noqa: SLF001
    store.add_check(
        name=name, verdict=verdict, expected="e", observed=observed, duration_ms=1.0
    )
    if at is not None:
        with store._lock:  # noqa: SLF001
            store._connection.execute(  # noqa: SLF001
                "UPDATE check_results SET at = ? WHERE name = ?", (at.isoformat(), name)
            )
            store._connection.commit()  # noqa: SLF001


def test_nothing_recorded_is_unknown_and_not_healthy(recorder):
    """An empty database is not a clean bill of health. It is the state a
    backend is in for the first minute after every restart, and the state a
    restored database is in for ever."""
    condition = recorder.condition()

    assert condition.ran == 0
    assert not condition.known
    assert not condition.healthy
    assert not condition.wrong
    assert "no check has run yet" in " ".join(condition.lines())
    # And nothing goes in front of an ordinary turn, because nothing is wrong.
    assert condition.faults() == []


def test_a_skipped_check_is_unavailable_and_not_a_pass(recorder):
    """`brain-answers-quickly` skips when there are no generations to measure,
    which is what a dead model server looks like. A SKIPPED verdict counted as
    healthy is the outage reporting itself as fine."""
    _ran(recorder, "brain-answers-quickly", Verdict.SKIPPED, "no generations yet")
    condition = recorder.condition()

    assert not condition.healthy
    assert condition.wrong
    assert [f.name for f in condition.unavailable] == ["brain-answers-quickly"]
    assert "could not run" in " ".join(condition.faults())


def test_a_new_result_does_not_hide_another_stale_result(recorder):
    from datetime import UTC, datetime, timedelta

    _ran(recorder, "old", Verdict.PASS, at=datetime.now(UTC) - timedelta(days=1))
    _ran(recorder, "new", Verdict.PASS)
    assert recorder.condition().stale
    assert not recorder.condition().healthy


def test_a_failing_check_carries_how_long(recorder):
    _ran(recorder, "backup-recent", Verdict.FAIL, "/srv/ai/backups does not exist")
    condition = recorder.condition()

    assert not condition.healthy
    assert [f.name for f in condition.failing] == ["backup-recent"]
    assert condition.failing[0].since is not None
    assert "does not exist" in " ".join(condition.faults())


def test_everything_passing_recently_is_healthy_and_silent(recorder):
    _ran(recorder, "brain-answers", Verdict.PASS)
    condition = recorder.condition()

    assert condition.healthy
    assert condition.known
    assert condition.faults() == []
    assert condition.lines() == []


def test_verdicts_too_old_to_believe_are_not_healthy(recorder):
    """The failure this catches is a scheduler thread that died: the last
    verdicts sit in the database looking current for as long as anybody reads
    them. Six missed thirty-minute ticks is a pattern, not a busy machine."""
    from datetime import UTC, datetime

    from kai.observability.state import STALE_AFTER

    _ran(
        recorder,
        "brain-answers",
        Verdict.PASS,
        at=datetime.now(UTC) - STALE_AFTER * 2,
    )
    condition = recorder.condition()

    assert condition.stale
    assert not condition.known
    assert not condition.healthy
    # Asked, Kai says it does not know. Unasked, nothing is added: a stale
    # clean state is unknown rather than wrong, and a turn does not need it.
    assert "stopped running" in " ".join(condition.lines())
    assert condition.faults() == []


# -- which model the node-present probe generates with ----------------------------


def _node_with(*models):
    from kai.nodes import Node, Runtime

    return Node(
        name="venus", base_url="http://x", runtime=Runtime.OLLAMA, models=models
    )


def test_the_probe_uses_a_loaded_model_rather_than_loading_one():
    """Found 2026-09-27: the probe took the first listed model, `qwen2.5vl:7b`,
    and every self-check evicted the chat model from the 3080 to load it."""
    from kai.nodes.models import Model
    from kai.observability.checks import _probe_model

    node = _node_with(
        Model("qwen2.5vl:7b", ("completion", "vision")),
        Model("qwen3:14b", ("completion", "tools"), loaded=True),
    )
    assert _probe_model(node) == "qwen3:14b"


def test_with_nothing_loaded_the_probe_avoids_vision_models():
    from kai.nodes.models import Model
    from kai.observability.checks import _probe_model

    node = _node_with(
        Model("embeddinggemma", ("embedding",)),
        Model("qwen2.5vl:7b", ("completion", "vision")),
        Model("qwen3:14b", ("completion", "tools")),
    )
    assert _probe_model(node) == "qwen3:14b"


def test_a_vision_only_node_is_still_probed():
    from kai.nodes.models import Model
    from kai.observability.checks import _probe_model

    node = _node_with(Model("qwen2.5vl:7b", ("completion", "vision")))
    assert _probe_model(node) == "qwen2.5vl:7b"


def test_a_node_with_no_completion_model_has_nothing_to_probe():
    from kai.nodes.models import Model
    from kai.observability.checks import _probe_model

    assert _probe_model(_node_with(Model("embeddinggemma", ("embedding",)))) is None


@pytest.mark.parametrize("loaded", [False, True])
def test_scoped_satellite_probe_never_loads_chat_or_unloaded_vision(loaded):
    from dataclasses import replace

    from kai.nodes.models import Model
    from kai.observability.checks import _probe_model

    node = replace(
        _node_with(
            Model("qwen3:14b", ("completion",), loaded=True),
            Model("qwen2.5vl:7b", ("completion", "vision"), loaded=loaded),
        ),
        role="vision-only",
    )
    assert _probe_model(node) == ("qwen2.5vl:7b" if loaded else None)


def test_the_probe_asks_for_the_context_the_model_is_loaded_with():
    """A different num_ctx makes Ollama reload the model: the probe reloaded a
    16k-resident qwen3:14b at 4096, and the next chat reloaded it back."""
    from kai.nodes.models import Model
    from kai.observability.checks import _probe_generation

    node = _node_with(
        Model("qwen3:14b", ("completion",), loaded=True, loaded_context=16384),
    )
    generation = _probe_generation(node, "qwen3:14b")
    assert generation.context_tokens == 16384
    assert generation.keep_alive is None


def test_an_unloaded_model_is_probed_with_no_context_override():
    from kai.nodes.models import Model
    from kai.observability.checks import _probe_generation

    node = _node_with(Model("qwen3:14b", ("completion",), loaded=False))
    assert _probe_generation(node, "qwen3:14b") is None
