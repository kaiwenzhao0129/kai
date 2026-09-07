"""The orchestrator.

Two things are being tested and they pull in opposite directions. A run has to
get further than a single turn does - plan, work several steps, come back with
something. And it has to get there without ever widening the hole a model can
reach through: the interesting assertions are the ones about writes that did
*not* happen.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from kai.backend.agent import WritePolicy
from kai.backend.agent import run as agent_run
from kai.backend.orchestrator import Orchestrator
from kai.brain import Brain
from kai.brain.messages import Completion, Message, ToolCall
from kai.errors import RunFinishedError, RunNotFoundError, ToolPermissionError
from kai.orchestrator import ProposalState, Runs, RunStatus


class ScriptedAdapter:
    """Returns prepared completions; falls back to plain text when exhausted."""

    name = "scripted"
    model = "scripted"

    def __init__(self, script: list[Completion]) -> None:
        self._script = list(script)
        self.seen: list[list[Message]] = []

    def complete(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Completion:
        self.seen.append(list(messages))
        if self._script:
            return self._script.pop(0)
        return Completion(text="step done", model=self.model)

    def available(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return [self.model]


def _calls(*names_and_args) -> Completion:
    return Completion(
        text="",
        model="scripted",
        tool_calls=tuple(ToolCall(name=n, arguments=a) for n, a in names_and_args),
    )


@pytest.fixture
def runs():
    store = Runs.in_memory()
    yield store
    store.close()


@pytest.fixture
def build(enabled_tools, planner, runs, tmp_path):
    """An orchestrator over a scripted model, with tools confined to tmp_path."""

    def make(script: list[Completion]) -> Orchestrator:
        brain = Brain(ScriptedAdapter(script), system_prompt="SYS")
        return Orchestrator(brain, enabled_tools, planner, runs)

    return make


# -- the loop ------------------------------------------------------------


def test_a_run_plans_then_works_every_step(build, planner, runs):
    orchestrator = build([Completion(text="1. look\n2. think", model="scripted")])
    run = orchestrator.start("tidy the scratch directory")

    assert run.status is RunStatus.RUNNING
    assert len(planner.get(run.plan_id).steps) == 2

    finished = orchestrator.advance(run.id)
    assert finished.status is RunStatus.DONE
    assert [s.position for s in finished.steps] == [0, 1]
    assert planner.get(run.plan_id).next_step is None


def test_each_step_is_told_what_earlier_steps_established(build, planner):
    adapter_holder = []

    orchestrator = build([Completion(text="1. first\n2. second", model="scripted")])
    adapter_holder.append(orchestrator._brain._adapter)
    run = orchestrator.start("a two step goal")
    orchestrator.advance(run.id)

    # The prompt for step 2 must carry step 1's finding, and must not be the
    # whole prior conversation.
    last = adapter_holder[0].seen[-1]
    text = last[-1].content
    assert "Your step now: second" in text
    assert "first: step done" in text


def test_a_run_records_which_tools_it_used(build, tmp_path):
    (tmp_path / "note.txt").write_text("hello")
    orchestrator = build(
        [
            Completion(text="1. read the note", model="scripted"),
            _calls(("read_file", {"path": str(tmp_path / "note.txt")})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("read a note").id)
    assert run.steps[0].tools_used == ("read_file",)


# -- writes are held, never taken --------------------------------------------


def test_a_write_is_queued_and_the_file_is_untouched(build, tmp_path):
    target = tmp_path / "new.txt"
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", {"path": str(target), "content": "hi"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)

    assert run.status is RunStatus.AWAITING_APPROVAL
    assert len(run.queued) == 1
    assert run.queued[0].tool == "write_file"
    assert not target.exists(), "a queued write must not have happened"


def test_the_model_is_told_the_write_did_not_happen(enabled_tools, tmp_path):
    target = tmp_path / "new.txt"
    adapter = ScriptedAdapter(
        [_calls(("write_file", {"path": str(target), "content": "hi"}))]
    )
    outcome = agent_run(
        Brain(adapter, system_prompt="SYS"),
        enabled_tools,
        [Message(role="user", content="write it")],
        write_policy=WritePolicy.COLLECT,
    )
    queued = [m for m in outcome.messages if m.role == "tool"]
    assert "NOT run" in queued[0].content
    assert not target.exists()


def test_the_same_write_asked_for_twice_queues_once(enabled_tools, tmp_path):
    target = tmp_path / "new.txt"
    call = ("write_file", {"path": str(target), "content": "hi"})
    adapter = ScriptedAdapter([_calls(call), _calls(call)])
    outcome = agent_run(
        Brain(adapter, system_prompt="SYS"),
        enabled_tools,
        [Message(role="user", content="write it twice")],
        write_policy=WritePolicy.COLLECT,
    )
    assert len(outcome.proposals) == 1


def test_stop_is_still_the_default(enabled_tools, tmp_path):
    """The chat path must not have changed."""
    target = tmp_path / "new.txt"
    adapter = ScriptedAdapter(
        [_calls(("write_file", {"path": str(target), "content": "hi"}))]
    )
    outcome = agent_run(
        Brain(adapter, system_prompt="SYS"),
        enabled_tools,
        [Message(role="user", content="write it")],
    )
    assert outcome.stopped == "confirmation_required"
    assert outcome.proposals == []
    assert outcome.pending["tool"] == "write_file"


# -- approval ----------------------------------------------------------------


def test_approving_runs_the_write_and_finishes_the_run(build, tmp_path):
    target = tmp_path / "new.txt"
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", {"path": str(target), "content": "hi"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)
    approved = orchestrator.approve(run.id, [run.queued[0].id])

    assert approved.status is RunStatus.DONE
    assert target.read_text() == "hi"
    assert approved.proposals[0].state is ProposalState.APPROVED


def test_declining_leaves_the_file_alone(build, tmp_path):
    target = tmp_path / "new.txt"
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", {"path": str(target), "content": "hi"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)
    done = orchestrator.approve(run.id, [])

    assert done.status is RunStatus.DONE
    assert not target.exists()
    assert done.proposals[0].state is ProposalState.REJECTED


def test_a_refused_write_cannot_be_run_with_its_own_token(
    build, tmp_path, enabled_tools
):
    """Refusing must destroy the permission, not just record the refusal.

    The token is the whole of the permission. `ToolManager.execute` checks it
    and the fingerprint it was issued against, and never looks at a run - so
    before this, the write a person had just refused was still executable by
    anything holding the token, for as long as the confirmation lifetime
    allowed. That lifetime is an hour. The run record, meanwhile, said
    ``rejected``, which is worse than saying nothing at all.
    """
    target = tmp_path / "new.txt"
    arguments = {"path": str(target), "content": "hi"}
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", arguments)),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)
    token = run.queued[0].token

    orchestrator.approve(run.id, [])

    assert enabled_tools.answerable_for(token) is None
    with pytest.raises(ToolPermissionError):
        enabled_tools.execute("write_file", arguments, confirmation=token)
    assert not target.exists()


def test_refusing_one_does_not_disarm_the_one_approved(build, tmp_path):
    """The other half of the same guarantee, and the way to get it wrong.

    Revoking on refusal must reach exactly the refused proposals. A revoke that
    swept the batch would take the approved write's token with it, and the
    person's yes would fail as an expired token - a refusal wearing the costume
    of a restart.
    """
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    orchestrator = build(
        [
            Completion(text="1. write both", model="scripted"),
            _calls(
                ("write_file", {"path": str(first), "content": "a"}),
                ("write_file", {"path": str(second), "content": "b"}),
            ),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write two files").id)
    done = orchestrator.approve(run.id, [run.queued[0].id])

    assert first.read_text() == "a"
    assert not second.exists()
    assert done.proposals[0].state is ProposalState.APPROVED


def test_silence_about_a_write_is_a_no(build, tmp_path):
    """Approving some must reject the rest, not leave them pending."""
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    orchestrator = build(
        [
            Completion(text="1. write both", model="scripted"),
            _calls(
                ("write_file", {"path": str(first), "content": "a"}),
                ("write_file", {"path": str(second), "content": "b"}),
            ),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write two files").id)
    assert len(run.queued) == 2

    approved_id = run.queued[0].id
    done = orchestrator.approve(run.id, [approved_id])
    states = {p.id: p.state for p in done.proposals}

    assert first.read_text() == "a"
    assert not second.exists()
    assert states.pop(approved_id) is ProposalState.APPROVED
    assert set(states.values()) == {ProposalState.REJECTED}
    assert done.queued == ()


def test_a_stale_token_cannot_be_approved(build, tmp_path, enabled_tools):
    """A token the manager no longer holds is expired, not silently retried."""
    target = tmp_path / "new.txt"
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", {"path": str(target), "content": "hi"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)

    enabled_tools._pending.clear()  # what a restart does

    done = orchestrator.approve(run.id, [run.queued[0].id])
    assert done.proposals[0].state is ProposalState.EXPIRED
    assert not target.exists()


def test_approving_a_run_that_is_not_waiting_does_nothing(build):
    orchestrator = build([Completion(text="1. look", model="scripted")])
    run = orchestrator.advance(orchestrator.start("just look").id)
    assert run.status is RunStatus.DONE
    assert orchestrator.approve(run.id, []).status is RunStatus.DONE


# -- stopping ----------------------------------------------------------------


def test_cancelling_rejects_whatever_was_queued(build, tmp_path):
    target = tmp_path / "new.txt"
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", {"path": str(target), "content": "hi"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)
    cancelled = orchestrator.cancel(run.id)

    assert cancelled.status is RunStatus.CANCELLED
    assert cancelled.proposals[0].state is ProposalState.REJECTED
    assert cancelled.queued == ()
    assert not target.exists()


def test_cancelling_destroys_the_tokens_it_was_holding(build, tmp_path, enabled_tools):
    """`RunStore.cancel` names this trap; it only closed half of it.

    Its docstring says a cancelled run holding approvable actions is a trap,
    *"because approving one later would act on a decision the person already
    reversed"*. Marking the proposals rejected shuts the `/runs` door. The
    token opens a different one, at `POST /tools/execute`, which never looks at
    a run at all.
    """
    target = tmp_path / "new.txt"
    arguments = {"path": str(target), "content": "hi"}
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", arguments)),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)
    token = run.queued[0].token

    orchestrator.cancel(run.id)

    assert enabled_tools.answerable_for(token) is None
    with pytest.raises(ToolPermissionError):
        enabled_tools.execute("write_file", arguments, confirmation=token)
    assert not target.exists()


def test_cancelling_a_finished_run_is_still_harmless(build):
    """Nothing queued, nothing to revoke, and no second cancellation."""
    orchestrator = build([Completion(text="1. look", model="scripted")])
    run = orchestrator.advance(orchestrator.start("just look").id)
    assert run.status is RunStatus.DONE
    assert orchestrator.cancel(run.id).status is RunStatus.DONE


def test_a_finished_run_does_not_advance_again(build, runs):
    orchestrator = build([Completion(text="1. look", model="scripted")])
    run = orchestrator.advance(orchestrator.start("just look").id)
    assert orchestrator.advance(run.id).status is RunStatus.DONE
    with pytest.raises(RunFinishedError):
        runs.record_step(run.id, position=9, description="x", answer="y")


def test_the_step_budget_stops_a_run(enabled_tools, planner, runs):
    brain = Brain(
        ScriptedAdapter([Completion(text="1. a\n2. b\n3. c", model="scripted")]),
        system_prompt="SYS",
    )
    orchestrator = Orchestrator(brain, enabled_tools, planner, runs, max_steps=2)
    run = orchestrator.advance(orchestrator.start("three steps").id)

    assert run.status is RunStatus.BLOCKED
    assert run.stopped == "step_budget"
    assert len(run.steps) == 2
    assert planner.get(run.plan_id).next_step.description == "c"


def test_a_run_survives_being_reloaded(build, tmp_path, runs):
    target = tmp_path / "new.txt"
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", {"path": str(target), "content": "hi"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)

    reloaded = runs.get(run.id)
    assert reloaded.status is RunStatus.AWAITING_APPROVAL
    assert reloaded.goal == "write a file"
    assert reloaded.queued[0].summary == run.queued[0].summary


def test_resume_refuses_while_writes_are_undecided(build, tmp_path, runs):
    target = tmp_path / "new.txt"
    orchestrator = build(
        [
            Completion(text="1. write the file", model="scripted"),
            _calls(("write_file", {"path": str(target), "content": "hi"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a file").id)
    with pytest.raises(RunFinishedError, match="awaiting a decision"):
        runs.resume(run.id)


def test_an_unknown_run_is_an_error(runs):
    with pytest.raises(RunNotFoundError):
        runs.get(4242)


def test_the_same_write_proposed_by_two_steps_is_shown_once(build, tmp_path):
    """The agent loop dedupes within a step; the run must dedupe across them.

    A model that says "create the file" in one step and "write the lines" in
    the next commonly emits the identical call twice. Showing a person the same
    deletion twice makes them work out whether it means one file or two.
    """
    target = tmp_path / "out.txt"
    call = ("write_file", {"path": str(target), "content": "x"})
    orchestrator = build(
        [
            Completion(text="1. make it\n2. fill it", model="scripted"),
            _calls(call),  # step 1
            Completion(text="made it", model="scripted"),
            _calls(call),  # step 2, identical
        ]
    )
    run = orchestrator.advance(orchestrator.start("make and fill a file").id)

    assert len(run.steps) == 2
    assert len(run.queued) == 1, "one action, one decision"


def test_two_different_writes_are_both_shown(build, tmp_path):
    """Dedupe must key on the arguments, not on the tool."""
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    orchestrator = build(
        [
            Completion(text="1. write a\n2. write b", model="scripted"),
            _calls(("write_file", {"path": str(first), "content": "a"})),
            Completion(text="wrote a", model="scripted"),
            _calls(("write_file", {"path": str(second), "content": "b"})),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write two files").id)
    assert len(run.queued) == 2


# -- conflicting writes ------------------------------------------------------
#
# Found by running a real qwen3:14b plan: two steps each proposed a write to
# INVENTORY.txt with different content, so the fingerprints differed, so both
# queued. Both were approved, both ran, and the second silently overwrote the
# first. A person reviewing that batch saw two unrelated-looking writes.


def _write(target, content):
    return _calls(("write_file", {"path": str(target), "content": content}))


def test_two_writes_to_one_file_are_reported_as_one_conflict(build, tmp_path):
    target = tmp_path / "out.txt"
    orchestrator = build(
        [
            Completion(text="1. draft it\n2. improve it", model="scripted"),
            _write(target, "first attempt"),
            Completion(text="drafted", model="scripted"),
            _write(target, "second, better attempt"),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a summary").id)

    assert len(run.queued) == 2, "both are still offered; nothing is hidden"
    assert len(run.conflicts) == 1
    assert [p.id for p in run.conflicts[0]] == [p.id for p in run.queued]
    assert run.conflicts[0][0].target == str(target)


def test_writes_to_different_files_do_not_conflict(build, tmp_path):
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    orchestrator = build(
        [
            Completion(text="1. write a\n2. write b", model="scripted"),
            _write(first, "a"),
            Completion(text="wrote a", model="scripted"),
            _write(second, "b"),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write two files").id)
    assert len(run.queued) == 2
    assert run.conflicts == ()


def test_a_read_tool_never_conflicts(build, tmp_path):
    """Reading the same file twice collides with nothing, so READ tools declare
    no target."""
    from kai.tools import target_of

    (tmp_path / "a.txt").write_text("x")
    orchestrator = build([Completion(text="1. look", model="scripted")])
    tools = orchestrator._tools
    assert target_of(tools.get("read_file"), {"path": "/a.txt"}) is None
    assert target_of(tools.get("write_file"), {"path": "/a.txt"}) == "/a.txt"


def test_a_conflict_is_ordered_oldest_first(build, tmp_path):
    """So "the last one wins" names the right one."""
    target = tmp_path / "out.txt"
    orchestrator = build(
        [
            Completion(text="1. a\n2. b\n3. c", model="scripted"),
            _write(target, "one"),
            Completion(text="a", model="scripted"),
            _write(target, "two"),
            Completion(text="b", model="scripted"),
            _write(target, "three"),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write it three times").id)

    group = run.conflicts[0]
    assert len(group) == 3
    assert [p.arguments["content"] for p in group] == ["one", "two", "three"]


def test_approving_both_overwriting_writes_runs_them_in_order(build, tmp_path):
    """Surfaced, not resolved. Collapsing would mean running something that was
    never listed, and two calls to one target are not always equivalent to the
    last of them.

    So approving both does what it says: both run, in order, and the earlier
    one's work is thrown away. Which is exactly why a person should be told
    they are about to do that.
    """
    target = tmp_path / "out.txt"
    orchestrator = build(
        [
            Completion(text="1. draft\n2. improve", model="scripted"),
            _calls(
                (
                    "write_file",
                    {"path": str(target), "content": "first", "overwrite": True},
                )
            ),
            Completion(text="drafted", model="scripted"),
            _calls(
                (
                    "write_file",
                    {"path": str(target), "content": "second", "overwrite": True},
                )
            ),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a summary").id)
    assert len(run.conflicts) == 1

    done = orchestrator.approve(run.id, [p.id for p in run.queued])
    assert done.status is RunStatus.DONE
    assert target.read_text() == "second", "in order, and the last one wins"


def test_approving_both_non_overwriting_writes_fails_the_second(build, tmp_path):
    """The other half of why this needs surfacing.

    Without `overwrite`, the second write does not silently win - it fails,
    because the first one created the file. Either way the person who approved
    both got an outcome they did not choose: wasted work, or a confusing error
    at the end of a batch they thought they had read.
    """
    target = tmp_path / "out.txt"
    orchestrator = build(
        [
            Completion(text="1. draft\n2. improve", model="scripted"),
            _write(target, "first"),
            Completion(text="drafted", model="scripted"),
            _write(target, "second"),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a summary").id)
    done = orchestrator.approve(run.id, [p.id for p in run.queued])

    outcomes = [p.state for p in done.proposals]
    assert ProposalState.APPROVED in outcomes
    assert ProposalState.FAILED in outcomes
    assert target.read_text() == "first"


def test_only_the_later_write_can_be_approved(build, tmp_path):
    """What the conflict report is for: seeing it, a person picks one."""
    target = tmp_path / "out.txt"
    orchestrator = build(
        [
            Completion(text="1. draft\n2. improve", model="scripted"),
            _write(target, "first"),
            Completion(text="drafted", model="scripted"),
            _write(target, "second"),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a summary").id)
    latest = run.conflicts[0][-1]
    done = orchestrator.approve(run.id, [latest.id])

    assert target.read_text() == "second"
    states = {p.id: p.state for p in done.proposals}
    assert states[latest.id] is ProposalState.APPROVED
    assert all(
        state is ProposalState.REJECTED
        for pid, state in states.items()
        if pid != latest.id
    )


def test_a_resolved_proposal_leaves_the_conflict(build, tmp_path):
    """Conflicts are about what is still undecided."""
    target = tmp_path / "out.txt"
    orchestrator = build(
        [
            Completion(text="1. draft\n2. improve", model="scripted"),
            _write(target, "first"),
            Completion(text="drafted", model="scripted"),
            _write(target, "second"),
        ]
    )
    run = orchestrator.advance(orchestrator.start("write a summary").id)
    assert run.conflicts

    done = orchestrator.approve(run.id, [run.conflicts[0][-1].id])
    assert done.conflicts == (), "nothing is queued any more"


def test_an_older_run_database_gains_the_target_column(tmp_path):
    """CREATE TABLE IF NOT EXISTS does nothing to a table that already exists."""
    import sqlite3

    from kai.orchestrator.store import Store as RunStore

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE runs (id INTEGER PRIMARY KEY, goal TEXT NOT NULL, "
        "plan_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'running', "
        "stopped TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);"
        "CREATE TABLE run_proposals (id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, "
        "tool TEXT NOT NULL, arguments TEXT NOT NULL DEFAULT '{}', "
        "permission TEXT NOT NULL, summary TEXT NOT NULL, token TEXT NOT NULL, "
        "state TEXT NOT NULL DEFAULT 'queued', detail TEXT, created_at TEXT NOT NULL);"
    )
    old.execute(
        "INSERT INTO runs (goal, plan_id, created_at, updated_at) VALUES "
        "('an old goal', 1, '2026-08-01T00:00:00+00:00', '2026-08-01T00:00:00+00:00')"
    )
    old.execute(
        "INSERT INTO run_proposals (run_id, tool, permission, summary, token, "
        "created_at) VALUES (1, 'write_file', 'write', 'an old write', 'tok', "
        "'2026-08-01T00:00:00+00:00')"
    )
    old.commit()
    old.close()

    store = RunStore(path)
    recovered = store.get_run(1)
    assert recovered.proposals[0].tool == "write_file"
    assert recovered.proposals[0].target is None, "an old row has no target"
    assert recovered.conflicts == ()
    store.close()
