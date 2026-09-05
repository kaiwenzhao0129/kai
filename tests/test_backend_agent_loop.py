"""Module 25: Kai noticing it has been handed a thing with a middle.

`docs/planner.md` draws the distinction: *"Prepare for my UCSD move" is not a
question with an answer. It is a thing with a middle.* Kai has been able to hold
those since Module 7 and a conversation could not reach any of it.

The property every test here is really defending is that **proposing is not
doing**. A plan drafted this way starts nothing, runs nothing and schedules
nothing, which is what lets a READ-only agent loop draft one at all.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.brain import Brain
from kai.brain.messages import ToolCall
from kai.orchestrator import Runs
from kai.router import TaskKind
from kai.tools import Permission
from kai.tools.builtin.plans import ProposePlan

STEPS = "1. Book the movers\n2. Redirect the post\n3. Close the utilities"


@pytest.fixture
def runs():
    store = Runs.in_memory()
    yield store
    store.close()


@pytest.fixture
def planning(
    config, adapter, memory, personality, planner, speech, diary, runs, tmp_path
):
    """A backend with tools on, so the model may ask to plan."""
    adapter.reply = STEPS
    app = create_app(
        config=replace(
            config,
            tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        runs=runs,
    )
    with TestClient(app) as client:
        yield client


def _ask_to_plan(client, adapter, goal="prepare for my UCSD move"):
    adapter.tool_calls = (ToolCall(name="propose_plan", arguments={"goal": goal}),)
    return client.post("/chat", json={"prompt": goal, "use_tools": True}).json()


# -- proposing is not doing --------------------------------------------------


def test_proposing_a_plan_starts_nothing(planning, adapter, planner, runs):
    """The whole reason this can be a READ tool."""
    _ask_to_plan(planning, adapter)

    assert planner.list(limit=10), "no plan was stored"
    assert runs.list(limit=10) == [], "a run was started; nothing may start one"


def test_the_tool_is_read_and_the_reason_is_that_it_starts_nothing():
    """A `READ` classification is a claim about side effects, and `docs/tools.md`
    requires it to be the honest one. This tool writes rows to Kai's own planner
    and touches nothing outside it: no run, no step, no execution, no schedule.
    """
    assert ProposePlan.permission is Permission.READ


def test_the_plan_reaches_the_reply_as_data(planning, adapter):
    """Prose the model repeated is not something a client can put a button on."""
    body = _ask_to_plan(planning, adapter)

    proposed = body["proposed_plan"]
    assert proposed["goal"] == "prepare for my UCSD move"
    assert proposed["steps"] == [
        "Book the movers",
        "Redirect the post",
        "Close the utilities",
    ]
    assert isinstance(proposed["plan_id"], int)


def test_the_model_is_told_plainly_that_nothing_started(planning, adapter):
    """A model told only "here is the plan" describes the move as under way.

    Same failure the orchestrator's `QUEUED_NOTICE` is written against, and the
    same fix: say both things at once.
    """
    body = _ask_to_plan(planning, adapter)

    output = body["tools_used"][0]["output"]
    assert "NOTHING HAS BEEN STARTED" in output
    assert "no step has run" in output


def test_no_confirmation_is_required(planning, adapter):
    """It is READ, so the loop runs it and the turn completes."""
    body = _ask_to_plan(planning, adapter)

    assert body["pending_tool"] is None
    assert body["stopped"] is None


# -- the confirmation is the ordinary path -----------------------------------


def test_starting_the_plan_is_the_unchanged_runs_endpoint(planning, adapter, runs):
    """Kai proposes; a person starts. The starting is `POST /runs`, doing what
    it already did before this module existed."""
    plan_id = _ask_to_plan(planning, adapter)["proposed_plan"]["plan_id"]
    assert runs.list(limit=10) == []

    response = planning.post("/runs", json={"goal": "prepare for my UCSD move"})

    assert response.status_code in (200, 201)
    assert len(runs.list(limit=10)) == 1
    assert plan_id is not None


# -- drafting is routed like every other draft -------------------------------


def test_drafting_asks_for_reasoning(planning, adapter, monkeypatch):
    from kai.backend.interface import Interface

    asked: list[TaskKind] = []
    original = Interface.text

    def record(self, prompt, *, kind, system=None):
        asked.append(kind)
        return original(self, prompt, kind=kind, system=system)

    monkeypatch.setattr(Interface, "text", record)
    _ask_to_plan(planning, adapter)

    assert asked == [TaskKind.REASONING]


# -- nothing else changed ----------------------------------------------------


def test_with_tools_off_chat_is_exactly_as_it_was(planning, adapter):
    """The tool is opt-in with the rest of them. A plain question is a plain
    question, and pays nothing for the existence of planning."""
    body = planning.post("/chat", json={"prompt": "what is a mini PC?"}).json()

    assert body["proposed_plan"] is None
    assert body["tools_used"] == []
    assert body["text"] == STEPS  # the fake adapter's canned reply


def test_a_goal_that_is_blank_is_refused(planner):
    from kai.errors import ToolInputError

    tool = ProposePlan(planner, lambda goal: STEPS)
    with pytest.raises(ToolInputError):
        tool.run({"goal": "   "})


def test_the_tool_is_absent_when_there_is_nothing_to_draft_with(planner):
    """Registered like `vision_tools`: a tool that cannot work is noise in the
    registry, and after Module 14 it occupies one of twelve offered slots."""
    from kai.tools.builtin.plans import plan_tools

    assert plan_tools(planner, None) == ()
    assert plan_tools(None, lambda goal: STEPS) == ()
    assert len(plan_tools(planner, lambda goal: STEPS)) == 1
