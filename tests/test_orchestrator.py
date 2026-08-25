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
from kai.errors import RunFinishedError, RunNotFoundError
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
