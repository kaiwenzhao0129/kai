"""Planner: parsing model prose, plan state, and resumability."""

from __future__ import annotations

import pytest

from kai.errors import PlanNotFoundError
from kai.planner import Planner, PlanStatus, StepStatus, parse_steps


@pytest.fixture
def planner_():
    p = Planner.in_memory()
    yield p
    p.close()


# -- parsing model output -----------------------------------------------------


def test_numbered_list_with_preamble_and_signoff() -> None:
    """Models add framing. Only the marked lines are steps."""
    assert parse_steps(
        "Here is a plan:\n"
        "1. Check housing\n"
        "2. Make a checklist\n"
        "- Set reminders\n"
        "Good luck!"
    ) == ["Check housing", "Make a checklist", "Set reminders"]


def test_bare_list_is_accepted_when_nothing_is_marked() -> None:
    assert parse_steps("Check housing\nMake a checklist") == [
        "Check housing",
        "Make a checklist",
    ]


def test_headings_are_dropped() -> None:
    assert "Steps:" not in parse_steps("Steps:\n- One\n- Two")


@pytest.mark.parametrize("text", ["", "   ", "\n\n"])
def test_nothing_usable_gives_nothing(text: str) -> None:
    assert parse_steps(text) == []


def test_limit_is_respected() -> None:
    assert len(parse_steps("\n".join(f"- step {i}" for i in range(50)))) == 20


# -- creating -----------------------------------------------------------------


def test_create_with_explicit_steps(planner_) -> None:
    plan = planner_.create("Prepare for my UCSD move", ["Check housing", "Pack"])
    assert plan.goal == "Prepare for my UCSD move"
    assert [s.description for s in plan.steps] == ["Check housing", "Pack"]
    assert plan.status is PlanStatus.ACTIVE


def test_draft_uses_the_injected_drafter(planner_) -> None:
    """The planner decides what a plan is; the model only supplies wording."""
    seen: list[str] = []

    def drafter(goal: str) -> str:
        seen.append(goal)
        return "1. Check housing\n2. Review deadlines"

    plan = planner_.draft("Prepare for my UCSD move", drafter)
    assert seen == ["Prepare for my UCSD move"]
    assert len(plan.steps) == 2


def test_draft_needs_no_model(planner_) -> None:
    assert len(planner_.draft("A real goal", lambda g: "- one").steps) == 1


def test_drafter_returning_nothing_is_an_error(planner_) -> None:
    """An empty plan is worse than a failure - it looks like progress."""
    with pytest.raises(ValueError, match="no usable steps"):
        planner_.draft("A real goal", lambda goal: "")


@pytest.mark.parametrize("goal", ["", "hi"])
def test_trivial_goal_rejected(planner_, goal: str) -> None:
    with pytest.raises(ValueError, match="too short"):
        planner_.create(goal, ["a step"])


def test_plan_without_steps_rejected(planner_) -> None:
    with pytest.raises(ValueError, match="at least one step"):
        planner_.create("A real goal", ["  ", ""])


# -- resumability -------------------------------------------------------------


def test_next_step_answers_where_was_i(planner_) -> None:
    plan = planner_.create("A real goal", ["one", "two", "three"])
    assert plan.next_step.description == "one"
    plan = planner_.set_step(plan.steps[0].id, StepStatus.DONE)
    assert plan.next_step.description == "two"


def test_skipped_steps_count_as_progress_but_are_not_done(planner_) -> None:
    plan = planner_.create("A real goal", ["one", "two"])
    plan = planner_.set_step(plan.steps[0].id, StepStatus.SKIPPED, "not needed")
    assert plan.progress == (1, 2)
    assert plan.steps[0].status is StepStatus.SKIPPED
    assert plan.steps[0].notes == "not needed"


def test_blocked_step_is_still_pending_work(planner_) -> None:
    plan = planner_.create("A real goal", ["one", "two"])
    plan = planner_.set_step(plan.steps[0].id, StepStatus.BLOCKED, "waiting")
    assert plan.progress == (0, 2)
    assert plan.status is PlanStatus.ACTIVE


def test_finishing_the_last_step_finishes_the_plan(planner_) -> None:
    """Otherwise the system fills with plans that are actually done."""
    plan = planner_.create("A real goal", ["one", "two"])
    for step in plan.steps:
        plan = planner_.set_step(step.id, StepStatus.DONE)
    assert plan.status is PlanStatus.DONE


def test_adding_work_reopens_a_finished_plan(planner_) -> None:
    plan = planner_.create("A real goal", ["one"])
    plan = planner_.set_step(plan.steps[0].id, StepStatus.DONE)
    assert plan.status is PlanStatus.DONE
    plan = planner_.add_step(plan.id, "something else came up")
    assert plan.status is PlanStatus.ACTIVE
    assert plan.next_step.description == "something else came up"


def test_abandoned_plans_are_kept(planner_) -> None:
    """Knowing a goal was dropped is information."""
    plan = planner_.create("A real goal", ["one"])
    plan = planner_.set_status(plan.id, PlanStatus.ABANDONED)
    assert planner_.get(plan.id).status is PlanStatus.ABANDONED


def test_listing_defaults_to_active(planner_) -> None:
    active = planner_.create("An active goal", ["one"])
    done = planner_.create("A finished goal", ["one"])
    planner_.set_step(done.steps[0].id, StepStatus.DONE)
    assert [p.id for p in planner_.list()] == [active.id]


def test_unknown_plan_and_step(planner_) -> None:
    with pytest.raises(PlanNotFoundError):
        planner_.get(999)
    with pytest.raises(PlanNotFoundError):
        planner_.set_step(999, StepStatus.DONE)
    with pytest.raises(PlanNotFoundError):
        planner_.add_step(999, "x")


def test_summary_is_one_line(planner_) -> None:
    plan = planner_.create("Prepare for my UCSD move", ["Check housing"])
    summary = planner_.summarise(plan)
    assert "\n" not in summary
    assert "0/1" in summary
    assert "Check housing" in summary


# -- endpoints ----------------------------------------------------------------


def test_create_with_steps_then_advance(client) -> None:
    plan = client.post(
        "/plans",
        json={"goal": "Prepare for my UCSD move", "steps": ["Check housing", "Pack"]},
    ).json()
    assert plan["total"] == 2
    assert plan["next_step"] == "Check housing"

    updated = client.patch(
        f"/plans/steps/{plan['steps'][0]['id']}",
        json={"status": "done", "notes": "found 3 options"},
    ).json()
    assert updated["done"] == 1
    assert updated["next_step"] == "Pack"


def test_create_without_steps_uses_the_model(client, adapter) -> None:
    adapter.reply = "1. Check housing\n2. Review deadlines"
    plan = client.post("/plans", json={"goal": "Prepare for my UCSD move"}).json()
    assert [s["description"] for s in plan["steps"]] == [
        "Check housing",
        "Review deadlines",
    ]
    assert "Break this goal into" in adapter.seen[-1][-1].content


def test_completing_every_step_completes_the_plan(client) -> None:
    plan = client.post(
        "/plans", json={"goal": "A real goal", "steps": ["one", "two"]}
    ).json()
    for step in plan["steps"]:
        result = client.patch(
            f"/plans/steps/{step['id']}", json={"status": "done"}
        ).json()
    assert result["status"] == "done"


def test_listing_and_fetching(client) -> None:
    created = client.post(
        "/plans", json={"goal": "A real goal", "steps": ["one"]}
    ).json()
    assert [p["id"] for p in client.get("/plans").json()] == [created["id"]]
    assert client.get(f"/plans/{created['id']}").json()["goal"] == "A real goal"


def test_abandoning_a_plan(client) -> None:
    created = client.post(
        "/plans", json={"goal": "A real goal", "steps": ["one"]}
    ).json()
    assert (
        client.patch(f"/plans/{created['id']}", json={"status": "abandoned"}).json()[
            "status"
        ]
        == "abandoned"
    )
    assert client.get("/plans").json() == []


def test_unknown_plan_is_reported(client) -> None:
    assert client.get("/plans/9999").json()["error"] == "PlanNotFoundError"


def test_invalid_goal_is_422(client) -> None:
    assert client.post("/plans", json={"goal": "hi"}).status_code == 422


def test_status_counts_active_plans(client) -> None:
    assert client.get("/status").json()["active_plans"] == 0
    client.post("/plans", json={"goal": "A real goal", "steps": ["one"]})
    assert client.get("/status").json()["active_plans"] == 1
