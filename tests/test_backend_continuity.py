"""Module 26: a conversation is told about its own work, and not everyone's.

Before this, `ContextBuilder.working()` took no conversation argument, because
there was no column to filter on. Every conversation was told about every plan -
ask about a birthday and Kai would mention the house move in the same breath.

The rule these tests defend is not "filter by conversation". It is **this
conversation's work plus work belonging to nobody**, because a plan from
`POST /plans` or from a scheduled task has no conversation, and hiding it would
make Kai forget something it is genuinely in the middle of.
"""

from __future__ import annotations

import sqlite3

import pytest

from kai.backend.context import ContextBuilder
from kai.backend.interface import current_conversation
from kai.planner import Planner
from kai.planner.store import Store


@pytest.fixture
def plans():
    store = Planner.in_memory()
    yield store
    store.close()


def _three_plans(plans: Planner) -> None:
    plans.create("prepare for the UCSD move", ["book movers"], conversation_id=1)
    plans.create("plan Sam's birthday", ["book restaurant"], conversation_id=2)
    plans.create("quarterly backup audit", ["check /srv/ai"])


# -- what a conversation is told ---------------------------------------------


def test_a_conversation_sees_its_own_work(plans):
    _three_plans(plans)
    block = ContextBuilder(planner=plans).working(1)

    assert "UCSD move" in block


def test_a_conversation_is_not_told_about_another_ones(plans):
    """The defect, exactly: ask about the birthday, hear about the house move."""
    _three_plans(plans)
    block = ContextBuilder(planner=plans).working(2)

    assert "Sam's birthday" in block
    assert "UCSD move" not in block


def test_work_belonging_to_nobody_is_shown_to_everybody(plans):
    """A plan from `POST /plans` or a scheduled task has no conversation.

    Hiding it would be a worse failure than the one scoping fixes, and a silent
    one: Kai would stop mentioning something it is actually in the middle of.
    """
    _three_plans(plans)
    builder = ContextBuilder(planner=plans)

    assert "backup audit" in builder.working(1)
    assert "backup audit" in builder.working(2)
    assert "backup audit" in builder.working(None)


def test_a_conversationless_request_sees_only_unattached_work(plans):
    """The client-supplies-history case. It has no id to be scoped by, and must
    not therefore inherit somebody else's."""
    _three_plans(plans)
    block = ContextBuilder(planner=plans).working(None)

    assert "backup audit" in block
    assert "UCSD move" not in block
    assert "Sam's birthday" not in block


def test_recall_passes_the_conversation_through(plans):
    """`working()` is reached through `recall()`, which is what the chat path
    actually calls."""
    _three_plans(plans)
    context, _, degraded = ContextBuilder(planner=plans).recall("anything", 2)

    assert context is not None
    assert "Sam's birthday" in context
    assert "UCSD move" not in context
    assert degraded == ()  # a healthy read reports nothing degraded


# -- listing for a person is unchanged ---------------------------------------


def test_listing_plans_still_shows_all_of_them(plans):
    """Scoping is for what the *model* is told. A person looking at their plans
    wants all of them, so `scoped` is off by default and every existing caller
    keeps working."""
    _three_plans(plans)

    assert len(plans.list(limit=10)) == 3


# -- the tool records where it was asked -------------------------------------


def test_a_plan_proposed_in_a_conversation_records_it(plans):
    from kai.tools.builtin.plans import ProposePlan

    tool = ProposePlan(plans, lambda goal: "1. one\n2. two")
    token = current_conversation.set(7)
    try:
        result = tool.run({"goal": "prepare for the UCSD move"})
    finally:
        current_conversation.reset(token)

    assert result.data["conversation_id"] == 7
    assert plans.get(result.data["plan_id"]).conversation_id == 7


def test_a_plan_proposed_outside_a_conversation_belongs_to_nobody(plans):
    from kai.tools.builtin.plans import ProposePlan

    tool = ProposePlan(plans, lambda goal: "1. one")
    result = tool.run({"goal": "prepare for the UCSD move"})

    assert result.data["conversation_id"] is None


def test_the_conversation_does_not_leak_between_turns(plans):
    """Ambient state that outlives its turn is the failure this shape invites,
    so `Interface.answer` resets rather than clearing."""
    assert current_conversation.get() is None
    token = current_conversation.set(3)
    current_conversation.reset(token)
    assert current_conversation.get() is None


# -- an older database ---------------------------------------------------------


def test_a_database_without_the_column_gains_it(tmp_path):
    """Same migration shape as `audit_log.trace`: look, add, log."""
    path = tmp_path / "plans.db"
    old = sqlite3.connect(path)
    old.executescript(
        """
        CREATE TABLE plans (
            id         INTEGER PRIMARY KEY,
            goal       TEXT NOT NULL,
            status     TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE plan_steps (
            id          INTEGER PRIMARY KEY,
            plan_id     INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
            position    INTEGER NOT NULL,
            description TEXT    NOT NULL,
            status      TEXT    NOT NULL DEFAULT 'pending',
            notes       TEXT,
            created_at  TEXT    NOT NULL,
            updated_at  TEXT    NOT NULL
        );
        INSERT INTO plans (goal, status, created_at, updated_at)
        VALUES ('an older plan', 'active', '2026-01-01T00:00:00+00:00',
                '2026-01-01T00:00:00+00:00');
        """
    )
    old.commit()
    old.close()

    store = Store(path)
    try:
        columns = {
            row["name"] for row in store._connection.execute("PRAGMA table_info(plans)")
        }
        assert "conversation_id" in columns
        # `None` is the truthful answer: it was made before anything recorded
        # where a plan came from, and guessing would be worse.
        assert store.get_plan(1).conversation_id is None
    finally:
        store.close()


# -- end to end, through chat -------------------------------------------------


def test_a_plan_proposed_in_a_chat_is_attributed_to_that_conversation(
    config, adapter, memory, personality, speech, diary, plans, tmp_path
):
    """The wiring, which is the part that silently breaks.

    Everything above tests a piece. This tests that the conversation actually
    travels from the HTTP request to the row in the database.
    """
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from kai.backend.app import create_app
    from kai.brain import Brain
    from kai.brain.messages import ToolCall

    adapter.reply = "1. Book the movers\n2. Redirect the post"
    app = create_app(
        config=replace(
            config,
            tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=plans,
        speech=speech,
        diary=diary,
    )
    with TestClient(app) as client:
        conversation = client.post("/memory/conversations").json()["id"]
        adapter.tool_calls = (
            ToolCall(name="propose_plan", arguments={"goal": "prepare for the move"}),
        )
        body = client.post(
            "/chat",
            json={
                "prompt": "prepare for the move",
                "use_tools": True,
                "conversation_id": conversation,
            },
        ).json()

    plan_id = body["proposed_plan"]["plan_id"]
    assert plans.get(plan_id).conversation_id == conversation
