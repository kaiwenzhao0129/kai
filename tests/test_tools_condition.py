"""Kai reading Kai's own instruments.

`specs/phase-5.md` §8 names the acceptance test for the whole phase — *"What
have you noticed about yourself lately?"* — and on 2026-09-14 the answer was
nothing. The eGPU dropped off the bus, the checks failed every thirty minutes
for thirty hours, `/console` showed all of it, and Kai answered questions
throughout with no way to know.

The same shape as `test_tools_diary.py`: built, tested, documented, and wired
to fewer participants than the claim implied.
"""

from __future__ import annotations

import pytest

from kai.brain.messages import ToolCall
from kai.observability import Recorder, Verdict
from kai.tools.base import Permission
from kai.tools.builtin.condition import ReadOwnCondition, condition_tools


@pytest.fixture
def recorder():
    built = Recorder.in_memory(node="venus")
    yield built
    built.close()


def recorded(
    recorder: Recorder,
    name: str,
    verdict: Verdict,
    n: int = 1,
    observed: str = "o",
) -> None:
    store = recorder._store  # noqa: SLF001
    for _ in range(n):
        store.add_check(
            name=name,
            verdict=verdict,
            expected="e",
            observed=observed,
            duration_ms=1.0,
        )


def test_it_is_a_read(recorder: Recorder) -> None:
    """It reads what was already recorded and changes nothing, so it runs
    inside the agent loop without confirmation."""
    assert ReadOwnCondition.permission is Permission.READ


def test_it_takes_no_arguments() -> None:
    """One question with one answer. A parameter here would be a way for the
    model to ask it wrongly."""
    assert ReadOwnCondition.parameters == ()


def test_a_healthy_kai_says_so_specifically(recorder: Recorder) -> None:
    """Absence is an answer, and a specific one — the argument `read_diary`
    makes. Left to guess, a model says it has no way of knowing."""
    recorded(recorder, "brain-answers", Verdict.PASS)

    result = ReadOwnCondition(recorder).run({})

    assert result.ok
    assert "Nothing is wrong" in result.output
    assert result.data["failing"] == 0
    assert result.data["findings"] == 0


def test_a_failing_check_is_named_with_what_it_saw(recorder: Recorder) -> None:
    recorded(
        recorder,
        "backup-recent",
        Verdict.FAIL,
        observed="/srv/ai/backups does not exist - is the backup disk mounted?",
    )

    result = ReadOwnCondition(recorder).run({})

    assert "backup-recent is failing" in result.output
    assert "is the backup disk mounted?" in result.output
    assert result.data["failing"] == 1


def test_it_reports_how_long_something_has_been_wrong(recorder: Recorder) -> None:
    """The part that distinguishes this from `/health`'s tally: a check failing
    *since yesterday morning* says what broke it."""
    recorded(recorder, "brain-answers", Verdict.FAIL, n=3)

    result = ReadOwnCondition(recorder).run({})

    assert "since" in result.output


def test_it_carries_what_the_critique_noticed(recorder: Recorder) -> None:
    """Not only the present tense. A check that fails 40% of the time is
    passing right now more often than not, and that is the failure the
    thirty-hour outage hid behind."""
    recorded(recorder, "brain-answers", Verdict.FAIL, n=40)
    recorded(recorder, "brain-answers", Verdict.PASS, n=60)

    result = ReadOwnCondition(recorder).run({})

    assert "going wrong lately" in result.output
    assert result.data["findings"] >= 1
    assert "fails-often" in result.data["concerns"]


def test_it_never_asks_a_model(recorder: Recorder, monkeypatch) -> None:
    """The reason `/observability/advice` is deliberately not this tool: a
    tool the model may reach for mid-sentence must not cost a generation.

    Asserted by breaking the advisor's door: if this tool ever reaches for
    advice, this test fails rather than getting slower.
    """
    import kai.backend.advice as advice

    def forbidden(*args, **kwargs):
        raise AssertionError("read_own_condition must not call a model")

    monkeypatch.setattr(advice, "advice_from", forbidden)
    recorded(recorder, "brain-answers", Verdict.FAIL, n=40)

    assert ReadOwnCondition(recorder).run({}).ok


def test_no_recorder_means_no_tool() -> None:
    """Like `diary_tools` and `vision_tools`: offer nothing rather than
    something that always answers "nothing is wired up"."""
    assert condition_tools(None) == ()
    assert len(condition_tools(object())) == 1


def test_the_app_registers_it(config, adapter, memory, personality) -> None:
    """The part this repository keeps getting wrong, asserted properly.

    Eleven times now something has been built, tested, and wired to fewer
    places than the claim implied — and a factory test cannot catch that,
    because `condition_tools(recorder)` returning one tool says nothing about
    whether `app.py` ever calls it. So this builds a real app with **no
    injected tool manager**, which is the only way `build_manager` actually
    runs, and asks the assembled registry.
    """
    from fastapi.testclient import TestClient

    from kai.backend.app import create_app
    from kai.brain import Brain

    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
    )
    with TestClient(app) as built:
        names = [tool["name"] for tool in built.get("/tools").json()]

    assert "read_own_condition" in names


# -- and the same fact reaching an ordinary turn -------------------------------


def test_a_failing_check_reaches_a_real_chat_turn(client, adapter) -> None:
    """Not the tool, and this is the half that matters more.

    The tool answers when Kai thinks to look. This asserts that a turn nobody
    asked anything special of carries the fact at all — which is the state
    2026-09-14 was missing: thirty hours of failing checks and every answer
    given as though the machine were fine.
    """
    store = client.app.state.recorder._store  # noqa: SLF001
    store.add_check(
        name="backup-recent",
        verdict=Verdict.FAIL,
        expected="an archive newer than 48h",
        observed="/srv/ai/backups does not exist",
        duration_ms=1.0,
    )

    assert client.post("/chat", json={"prompt": "how are you?"}).status_code == 200

    context = "\n".join(
        message.content for message in adapter.seen[-1] if message.role != "assistant"
    )
    assert "backup-recent is failing" in context
    assert "/srv/ai/backups does not exist" in context


def test_a_healthy_turn_carries_none_of_it(client, adapter) -> None:
    """The cost of this on a working machine must be zero tokens."""
    assert client.post("/chat", json={"prompt": "how are you?"}).status_code == 200

    context = "\n".join(message.content for message in adapter.seen[-1])
    assert "is failing" not in context


# -- the whole loop, with the model asking ------------------------------------
#
# Registered is not reachable. `read_own_condition` appears in `GET /tools`
# above, and that says nothing about whether a model mid-turn can ask for it
# and read the answer - which is the claim, and the thing eleven previous
# capabilities failed at.


@pytest.fixture
def answering(config, adapter, memory, personality, planner, speech, diary, tmp_path):
    """A backend with tools on and **no injected tool manager**, so the
    registry is the one `app.py` assembles."""
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from kai.backend.app import create_app
    from kai.brain import Brain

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
    )
    with TestClient(app) as built:
        yield built


def test_the_model_can_ask_and_gets_the_answer(answering, adapter) -> None:
    """model → tool selection → governor → read_own_condition → result → model.

    The whole path, driven by the model rather than by a test calling `run()`.
    """
    store = answering.app.state.recorder._store  # noqa: SLF001
    store.add_check(
        name="backup-recent",
        verdict=Verdict.FAIL,
        expected="an archive newer than 48h",
        observed="/srv/ai/backups does not exist",
        duration_ms=1.0,
    )
    adapter.tool_calls = (ToolCall(name="read_own_condition", arguments={}),)

    body = answering.post(
        "/chat",
        json={
            "prompt": "have you noticed anything wrong with yourself?",
            # The caller states it, and the API's default is `False` - which is
            # exactly why `/` sending no `use_tools` at all made every tool in
            # the registry unreachable from the front door. See `home_page.py`.
            "use_tools": True,
        },
    ).json()

    assert [call["tool"] for call in body["tools_used"]] == ["read_own_condition"]
    assert body["tools_used"][0]["data"]["state"] == "failing"
    # It ran without confirmation, which is the point of it being READ: no
    # `pending_tool`, nothing for a person to approve mid-sentence.
    assert body["pending_tool"] is None

    # And the result reached the model, rather than only the response envelope.
    conversation = "\n".join(
        message.content for message in adapter.seen[-1] if message.content
    )
    assert "backup-recent is failing" in conversation
    assert "/srv/ai/backups does not exist" in conversation


def test_the_tool_is_offered_when_the_question_is_about_kai(answering) -> None:
    """Tool *selection* must not withhold it from the question it exists for.

    Above `MIN_TOOLS_TO_SELECT` the builder offers only what the prompt
    overlaps, and a tool that is registered but never offered is invisible in
    exactly the way `context.py` warns about: the model never tried, and
    nothing anywhere says it would have.
    """
    from kai.backend.agent import tool_schemas
    from kai.backend.context import ContextBuilder

    schemas = tool_schemas(answering.app.state.tools)
    offered, withheld = ContextBuilder().select_tools(
        "have you noticed anything wrong with yourself lately?", schemas
    )

    assert "read_own_condition" in [s["function"]["name"] for s in offered]
    assert "read_own_condition" not in withheld


def test_a_halted_kai_will_not_even_look(answering, adapter) -> None:
    """The stop switch refuses READ too, and that is deliberate: an emergency
    stop means *do nothing*, and a halt with exceptions is one somebody has to
    reason about at the moment they have no attention to spare."""
    answering.app.state.governor.stop("testing")
    adapter.tool_calls = (ToolCall(name="read_own_condition", arguments={}),)

    response = answering.post(
        "/chat", json={"prompt": "how are you?", "use_tools": True}
    )

    # Not "the tool returned nothing" - the turn itself is refused, 503, with
    # the way to release it. Self-knowledge is not an exception to the stop.
    assert response.status_code == 503
    assert response.json()["error"] == "EmergencyStopError"
    assert "resume" in response.json()["hint"]
