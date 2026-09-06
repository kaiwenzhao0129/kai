"""Module 30: break it on purpose, and require it to come back.

**Nothing here touches the running system.** Every failure is induced against a
fake or an in-memory store, on a machine that is also serving a live backend.
Pulling a real cable or stopping the real Ollama container would be testing
production, and what is under test is whether Kai recovers - not whether the
owner can.

Eight of these nine already recovered correctly and had no test saying so. A
property that holds by construction and by nobody's assertion is one a refactor
removes quietly, so most of this file is writing down what was already true.

The ninth did not recover, and the fix is the rest of the module: **Kai's
ability to answer a question must not depend on its ability to remember it.**
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.backend.context import ContextBuilder
from kai.brain import Brain
from kai.brain.messages import ToolCall
from kai.errors import (
    AdapterUnavailableError,
    BrainTimeoutError,
    ExecutionTimeoutError,
)
from kai.memory import Memory


class _Broken:
    """A store whose every read raises, as one whose disk has gone would."""

    def __init__(self, error: type[Exception] = OSError) -> None:
        self._error = error

    def __getattr__(self, name):
        def explode(*args, **kwargs):
            raise self._error(f"{name}: the store is unavailable")

        return explode


def _app(config, adapter, memory, personality, planner, diary, **kw):
    return create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
        **kw,
    )


@pytest.fixture
def client_for(config, adapter, personality, planner, diary):
    def make(memory=None, **kw):
        app = _app(
            config,
            adapter,
            memory if memory is not None else Memory.in_memory(),
            personality,
            planner,
            diary,
            **kw,
        )
        return TestClient(app, raise_server_exceptions=False)

    return make


# -- the model, and everything that looks like the model ---------------------


def test_the_model_going_offline_is_503(client_for, adapter):
    """The network disappearing and the GPU going away both arrive here: the
    adapter cannot reach a model, and there is no answer to give."""
    adapter.raises = AdapterUnavailableError("connection refused")
    with client_for() as client:
        response = client.post("/chat", json={"prompt": "hello"})

    assert response.status_code == 503
    assert "connection refused" in response.json()["detail"]


def test_the_model_timing_out_is_504(client_for, adapter):
    adapter.raises = BrainTimeoutError("no answer in 120s")
    with client_for() as client:
        assert client.post("/chat", json={"prompt": "hi"}).status_code == 504


def test_a_stream_that_dies_reports_an_error_frame(client_for, adapter):
    """Not an HTTP status: by the time generation starts the status line has
    already been sent, which `chat.py` is explicit about."""
    adapter.raises = AdapterUnavailableError("gone")
    with client_for() as client:
        response = client.post("/chat/stream", json={"prompt": "hi"})

    assert response.status_code == 200
    assert "event: error" in response.text


def test_status_reports_a_model_that_is_down_and_health_does_not(client_for, adapter):
    """Two questions, two endpoints. `/health` is liveness - is this process
    answering - and `/status` is whether the thing actually works. `/health`
    saying `ok` while the model is down is correct, not a defect."""
    adapter.is_available = False
    with client_for() as client:
        assert client.get("/status").json()["brain_available"] is False
        assert client.get("/health").json()["status"] == "ok"


# -- tools -------------------------------------------------------------------


def test_a_tool_that_crashes_is_reported_to_the_model(config, enabled_tools):
    """A tool is arbitrary code. One that raises something nobody enumerated
    becomes a `ToolError`, and the loop tells the model and carries on."""
    from kai.backend import agent
    from kai.brain.messages import Completion

    class _Exploding:
        name = "explode"
        description = "raises"
        permission = enabled_tools.get("read_file").permission
        parameters = ()

        def run(self, arguments):
            raise RuntimeError("something nobody enumerated")

    from dataclasses import replace as _replace

    from kai.tools import build_manager

    tools = build_manager(_replace(config.tools, enabled=True), tools=(_Exploding(),))

    class _Brain:
        n = 0

        def complete(self, messages, schemas=None):
            _Brain.n += 1
            if _Brain.n == 1:
                return Completion(
                    text="", model="m", tool_calls=[ToolCall(name="explode")]
                )
            return Completion(text="I could not run that", model="m")

    outcome = agent.run(_Brain(), tools, [])

    assert outcome.completion.text == "I could not run that"
    assert any("error:" in m.content for m in outcome.messages if m.role == "tool")


def test_the_same_call_twice_stops_the_loop(config, enabled_tools):
    """A model looping does not loop forever."""
    from kai.backend import agent
    from kai.brain.messages import Completion

    class _Repeating:
        def complete(self, messages, schemas=None):
            return Completion(
                text="",
                model="m",
                tool_calls=[ToolCall(name="system_status", arguments={})],
            )

    outcome = agent.run(_Repeating(), enabled_tools, [])

    assert outcome.stopped == "repeated_call"


# -- the store going away ----------------------------------------------------


def test_a_dead_memory_store_no_longer_takes_the_answer_with_it(client_for):
    """The one failure that did not recover.

    Before Module 30 this was a 500: context assembly reads memory before the
    model is ever called, so a store that had gone took the turn with it. A
    person whose disk filled up got no assistant at all.
    """
    memory = Memory.in_memory()
    with client_for(memory=memory) as client:
        assert client.post("/chat", json={"prompt": "before"}).status_code == 200

        memory.close()
        response = client.post("/chat", json={"prompt": "after"})

    assert response.status_code == 200
    assert response.json()["text"]
    assert "memory" in response.json()["degraded"]


def test_a_healthy_turn_reports_nothing_degraded(client_for):
    """So the field means something when it is not empty."""
    with client_for() as client:
        assert client.post("/chat", json={"prompt": "hello"}).json()["degraded"] == []


def test_one_dead_source_does_not_silence_the_others(plans=None):
    """Knowledge is gone; the plans still reach the prompt."""
    from kai.planner import Planner

    planner = Planner.in_memory()
    try:
        planner.create("prepare for the move", ["book movers"])
        context, _, degraded = ContextBuilder(
            knowledge=_Broken(), planner=planner
        ).recall("anything")
    finally:
        planner.close()

    assert "book movers" in (context or "")
    assert degraded == ("knowledge",)


@pytest.mark.parametrize("source", ["memory", "knowledge", "events", "runs", "planner"])
def test_any_single_source_can_be_gone(source):
    """Each is attempted independently, so none of them is load-bearing."""
    context, _, degraded = ContextBuilder(**{source: _Broken()}).recall("anything")

    assert context is None or isinstance(context, str)
    assert degraded  # something was reported


def test_a_conversation_that_does_not_exist_is_still_404(client_for):
    """The boundary degrading must not cross. This is the caller being wrong,
    not the store being down, and swallowing it would turn a mistyped id into a
    confident answer with no history and no complaint."""
    with client_for() as client:
        response = client.post(
            "/chat", json={"prompt": "hello", "conversation_id": 9999}
        )

    assert response.status_code == 404


def test_a_failure_to_record_still_returns_the_answer(client_for, monkeypatch):
    """The answer is generated and paid for by the time recording runs. Throwing
    it away leaves the person without both the answer and the record, rather
    than just the record."""
    memory = Memory.in_memory()
    with client_for(memory=memory) as client:
        conversation = client.post("/memory/conversations").json()["id"]

        def refuse(*args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(type(memory), "add_turn", refuse)
        response = client.post(
            "/chat", json={"prompt": "hello", "conversation_id": conversation}
        )

    assert response.status_code == 200
    assert response.json()["text"]
    assert "recording" in response.json()["degraded"]


# -- work that outlives a process --------------------------------------------


def test_a_run_survives_the_process_that_started_it(tmp_path):
    """ "The machine reboots" is this, at the only layer a test can reach it:
    state is on disk and a new process finds it where the old one left it."""
    from kai.orchestrator import Runs
    from kai.orchestrator.store import Store

    path = str(tmp_path / "runs.db")
    first = Runs(Store(path))
    try:
        run_id = first.start("prepare for the move", plan_id=1).id
    finally:
        first.close()

    # A different process would open the same file the same way. This is as
    # close as a test gets to a reboot without rebooting anything.
    second = Runs(Store(path))
    try:
        recovered = second.get(run_id)
    finally:
        second.close()

    assert recovered.goal == "prepare for the move"
    assert recovered.id == run_id


def test_a_tool_that_hangs_is_abandoned_rather_than_waited_for(config):
    """Bounded rather than indefinite. Python cannot kill the thread, and the
    governor is honest about that - what it guarantees is that the caller is
    released, not that the work stopped."""
    import time

    from kai.governance import Governor
    from kai.tools import build_manager

    class _Hangs:
        name = "hangs"
        description = "never returns"
        permission = (
            build_manager(replace(config.tools, enabled=True))
            .get("system_status")
            .permission
        )
        parameters = ()

        def run(self, arguments):
            time.sleep(30)

    governor = Governor.in_memory(
        limits=replace(Governor.in_memory().limits, timeout_seconds=0.1)
    )
    try:
        tools = build_manager(
            replace(config.tools, enabled=True),
            tools=(_Hangs(),),
            governor=governor,
        )
        started = time.monotonic()
        with pytest.raises(ExecutionTimeoutError):
            tools.execute("hangs", {})
        elapsed = time.monotonic() - started
    finally:
        governor.close()

    assert elapsed < 5, "the caller was not released"


def test_a_stream_reports_degradation_too(client_for):
    """The gap Module 30 left, found on 2026-09-06.

    `POST /chat` reported what it could not reach and `POST /chat/stream` did
    not, so a streaming client got an answer quietly missing its memory - which
    is exactly the thing Module 30 says is indistinguishable from an answer by a
    system with nothing to remember.

    Both frames carry it, and not for symmetry: what could not be *read* is
    known before the first token, so a client can say so while the answer is
    still arriving, and what could not be *written* is only known at the end.
    """
    import json

    memory = Memory.in_memory()
    with client_for(memory=memory) as client:
        memory.close()
        response = client.post("/chat/stream", json={"prompt": "still there?"})

    frames = {}
    event = None
    for line in response.text.splitlines():
        if line.startswith("event: "):
            event = line.removeprefix("event: ")
        elif line.startswith("data: ") and event:
            frames[event] = json.loads(line.removeprefix("data: "))

    assert "memory" in frames["start"]["degraded"]
    assert "memory" in frames["done"]["degraded"]
