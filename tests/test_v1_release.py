"""Module 31: the v1 claims, as assertions rather than prose.

`phase-3.md` defines v1 as eight capabilities. Seven of the eight are checked
here end to end, and the eighth is checked to be **absent** - because a claim in
a README rots quietly, and the day a camera is plugged in somebody should be
told by a failing test rather than by a user.

This file adds no capability. If it ever needs a change to the source to pass,
something else has regressed.
"""

from __future__ import annotations

import pathlib
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai import __version__
from kai.backend.app import create_app
from kai.backend.routing import BrainProvider, Selector, classify
from kai.brain import Brain
from kai.brain.adapters.echo import EchoAdapter
from kai.brain.messages import ToolCall
from kai.memory import Memory
from kai.nodes import Model, Node, Probe, Registry, Runtime
from kai.router import Router


@pytest.fixture
def kai(config, adapter, memory, personality, planner, diary, tmp_path):
    app = create_app(
        config=replace(
            config,
            tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


# -- converse ----------------------------------------------------------------


def test_v1_can_converse(kai, adapter):
    body = kai.post("/chat", json={"prompt": "what is a mini PC?"}).json()

    assert body["text"] == adapter.reply
    assert body["route"]["model"], "the reply does not say which model answered"


# -- remember ----------------------------------------------------------------


def test_v1_can_remember(kai, adapter, memory):
    """A turn is recorded, and reaches the next prompt as history."""
    conversation = kai.post("/memory/conversations").json()["id"]
    kai.post(
        "/chat",
        json={"prompt": "my sister is called Sam", "conversation_id": conversation},
    )

    kai.post(
        "/chat", json={"prompt": "what is her name?", "conversation_id": conversation}
    )

    said = [m.content for messages in adapter.seen for m in messages]
    assert any("my sister is called Sam" in (c or "") for c in said)


# -- reason ------------------------------------------------------------------


def test_v1_can_reason(kai, adapter, planner):
    """A goal becomes a stored plan with ordered steps, and starts nothing."""
    adapter.reply = "1. Book the movers\n2. Redirect the post"
    adapter.tool_calls = (
        ToolCall(name="propose_plan", arguments={"goal": "prepare for the move"}),
    )

    body = kai.post(
        "/chat", json={"prompt": "prepare for the move", "use_tools": True}
    ).json()

    plan = planner.get(body["proposed_plan"]["plan_id"])
    assert [step.description for step in plan.steps] == [
        "Book the movers",
        "Redirect the post",
    ]


# -- use tools ---------------------------------------------------------------


def test_v1_can_use_a_read_tool_unattended(kai, adapter):
    adapter.tool_calls = (ToolCall(name="system_status", arguments={}),)

    body = kai.post(
        "/chat", json={"prompt": "how is the host?", "use_tools": True}
    ).json()

    assert [t["tool"] for t in body["tools_used"]] == ["system_status"]
    assert body["pending_tool"] is None


def test_v1_stops_before_changing_anything(kai, adapter, tmp_path):
    """The limit that comes with the claim, and it is not a footnote: every
    write waits for a person, and no amount of model output changes that."""
    adapter.tool_calls = (
        ToolCall(
            name="write_file",
            arguments={"path": str(tmp_path / "x.txt"), "content": "hello"},
        ),
    )

    body = kai.post("/chat", json={"prompt": "write a file", "use_tools": True}).json()

    assert body["stopped"] == "confirmation_required"
    assert body["pending_tool"]["tool"] == "write_file"
    assert not (tmp_path / "x.txt").exists(), "the write happened without approval"


# -- execute tasks -----------------------------------------------------------


def test_v1_can_run_a_task_unattended(kai):
    """Created through the API and run by a tick, not by a person.

    `noop` on purpose: this asserts that scheduled work runs unattended, and a
    task that also does something would be asserting two things and failing for
    either.
    """
    created = kai.post(
        "/tasks",
        json={
            "name": "a-scheduled-check",
            "action": "noop",
            "trigger": "every",
            "every_minutes": 1,
        },
    )
    assert created.status_code in (200, 201), created.text

    # The tick, called directly. It is the same method the background thread
    # calls; the thread is off in tests so that a scheduler firing whatever
    # happens to be due cannot race whatever a test is asserting.
    kai.app.state.scheduler.tick()

    task = kai.get(f"/tasks/{created.json()['id']}").json()
    assert task["last_run"] is not None, "the tick did not run it"
    assert task["last_outcome"] == "ok", task["last_outcome"]


# -- recover -----------------------------------------------------------------


def test_v1_keeps_answering_when_its_memory_is_gone(
    config, adapter, personality, planner, diary
):
    memory = Memory.in_memory()
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        memory.close()
        body = client.post("/chat", json={"prompt": "still there?"}).json()

    assert body["text"]
    assert "memory" in body["degraded"]


# -- multiple models, one machine --------------------------------------------


def test_v1_chooses_between_models(config):
    """The claim that is true. Two models, one machine, chosen by what the work
    needs rather than by configuration."""
    chat = Model(name="qwen3:14b", capabilities=("completion", "tools"))
    coder = Model(name="qwen2.5-coder:7b", capabilities=("completion", "tools"))

    def prober(runtime, base_url, timeout):
        return Probe(ok=True, latency_ms=5.0, models=(chat, coder))

    registry = Registry(
        [Node(name="local", base_url="local", runtime=Runtime.OLLAMA)], prober=prober
    )
    registry.refresh()
    selector = Selector(
        Router(registry), BrainProvider(config, Brain(EchoAdapter(model="m")))
    )

    talking = selector.select(classify("how are you?"))
    coding = selector.select(classify("fix the bug in this function"))

    # The route is the decision. Which `Brain` object served it is an
    # implementation detail - Module 22 reuses the configured brain when a route
    # resolves to the configured address, so asserting on the object would be
    # asserting on the cache rather than on the routing.
    assert talking.route.model.name == "qwen3:14b"
    assert coding.route.model.name == "qwen2.5-coder:7b"


# -- and the one that is false -----------------------------------------------


def test_v1_cannot_see_through_a_camera():
    """`phase-3.md` claims Kai can. It cannot, and this says so on purpose.

    `specs/28-vision.md` records the three measured reasons: no camera device,
    no vision model configured, and about 1.7 GB of VRAM free with the chat
    model resident. If this test ever fails because a camera appeared, that is
    the signal to update the release notes - not to delete the test.
    """
    assert not list(pathlib.Path("/dev").glob("video*")), (
        "a camera appeared; v1 says Kai cannot see, and the release notes now "
        "need updating"
    )


def test_being_shown_an_image_is_not_the_same_claim(kai):
    """Kai can be shown a picture. That is a different sentence, and this
    release does not satisfy the first one with the second."""
    response = kai.post(
        "/chat/image",
        files={"image": ("shot.png", b"\x89PNG", "image/png")},
        data={"prompt": "what is this?"},
    )

    # No vision model is configured, so it refuses - clearly, and without
    # taking the rest of Kai down with it.
    assert response.status_code == 501
    assert kai.post("/chat", json={"prompt": "hello"}).status_code == 200


# -- the version says what the claims support --------------------------------


def test_the_version_is_the_released_one():
    assert __version__ == "1.0.0"
