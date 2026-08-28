"""Run endpoints.

`/runs/{id}/approve` is the only route in Kai that can cause a write the user
did not name themselves, so most of what follows is about the shape of that
permission rather than about HTTP.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.brain.messages import Completion, Message, ToolCall
from kai.orchestrator import Runs


class ScriptedAdapter:
    name = "scripted"
    model = "scripted"

    def __init__(self, script: list[Completion]) -> None:
        self._script = list(script)

    def complete(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Completion:
        if self._script:
            return self._script.pop(0)
        return Completion(text="step done", model=self.model)

    def available(self) -> bool:
        return True

    def list_models(self) -> list[str]:
        return [self.model]


def _write_call(path, content="hi") -> Completion:
    return Completion(
        text="",
        model="scripted",
        tool_calls=(
            ToolCall(
                name="write_file",
                arguments={"path": str(path), "content": content},
            ),
        ),
    )


@pytest.fixture
def runs():
    store = Runs.in_memory()
    yield store
    store.close()


@pytest.fixture
def armed(config, memory, enabled_tools, personality, planner, runs):
    """A client whose model is scripted and whose tools are real but confined."""

    def build(script):
        app = create_app(
            config=config,
            brain=Brain(ScriptedAdapter(script), system_prompt="SYS"),
            memory=memory,
            tools=enabled_tools,
            personality=personality,
            planner=planner,
            runs=runs,
        )
        return TestClient(app, raise_server_exceptions=False)

    return build


def test_starting_a_run_plans_and_works_it(armed):
    client = armed([Completion(text="1. look around", model="scripted")])
    with client:
        body = client.post("/runs", json={"goal": "have a look around"}).json()
    assert body["status"] == "done"
    assert body["steps"][0]["description"] == "look around"
    assert body["awaiting"] == 0


def test_a_run_can_be_planned_without_being_worked(armed, planner):
    client = armed([Completion(text="1. look\n2. think", model="scripted")])
    with client:
        body = client.post(
            "/runs", json={"goal": "think it over", "advance": False}
        ).json()
    assert body["status"] == "running"
    assert body["steps"] == []
    assert len(planner.get(body["plan_id"]).steps) == 2


def test_a_queued_write_is_reported_but_not_made(armed, tmp_path):
    target = tmp_path / "new.txt"
    client = armed(
        [Completion(text="1. write it", model="scripted"), _write_call(target)]
    )
    with client:
        body = client.post("/runs", json={"goal": "write a file"}).json()

    assert body["status"] == "awaiting_approval"
    assert body["awaiting"] == 1
    proposal = body["proposals"][0]
    assert proposal["tool"] == "write_file"
    assert proposal["state"] == "queued"
    assert str(target) in proposal["summary"]
    assert not target.exists()


def test_the_confirmation_is_never_sent_to_the_client(armed, runs, tmp_path):
    """The batch is reviewed by id. A confirmation in a response body is one in
    a log, a proxy, and a browser history."""
    target = tmp_path / "new.txt"
    client = armed(
        [Completion(text="1. write it", model="scripted"), _write_call(target)]
    )
    with client:
        response = client.post("/runs", json={"goal": "write a file"})

    issued = runs.get(response.json()["id"]).queued[0].token
    assert issued, "the run should be holding a real confirmation"
    assert issued not in response.text


def test_approving_by_id_performs_the_write(armed, tmp_path):
    target = tmp_path / "new.txt"
    client = armed(
        [Completion(text="1. write it", model="scripted"), _write_call(target)]
    )
    with client:
        started = client.post("/runs", json={"goal": "write a file"}).json()
        proposal_id = started["proposals"][0]["id"]
        body = client.post(
            f"/runs/{started['id']}/approve", json={"approved": [proposal_id]}
        ).json()

    assert body["status"] == "done"
    assert body["proposals"][0]["state"] == "approved"
    assert target.read_text() == "hi"


def test_approving_nothing_rejects_everything(armed, tmp_path):
    target = tmp_path / "new.txt"
    client = armed(
        [Completion(text="1. write it", model="scripted"), _write_call(target)]
    )
    with client:
        started = client.post("/runs", json={"goal": "write a file"}).json()
        body = client.post(
            f"/runs/{started['id']}/approve", json={"approved": []}
        ).json()

    assert body["proposals"][0]["state"] == "rejected"
    assert not target.exists()


def test_an_id_from_another_run_is_not_approved(armed, tmp_path):
    """Ids are per-proposal, and approve only touches this run's own queue.

    Two clients rather than one script, because each run consumes an
    unpredictable number of completions and a shared script would interleave.
    They share the `runs` fixture, which is what makes the ids collide the way
    the test needs.
    """
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    with armed(
        [Completion(text="1. write a", model="scripted"), _write_call(first, "a")]
    ) as client_a:
        run_a = client_a.post("/runs", json={"goal": "write file a"}).json()

    with armed(
        [Completion(text="1. write b", model="scripted"), _write_call(second, "b")]
    ) as client_b:
        run_b = client_b.post("/runs", json={"goal": "write file b"}).json()
        foreign = run_a["proposals"][0]["id"]
        assert foreign not in [p["id"] for p in run_b["proposals"]]
        client_b.post(f"/runs/{run_b['id']}/approve", json={"approved": [foreign]})

    assert not first.exists(), "a run must not approve another run's write"
    assert not second.exists(), "an unnamed write must be rejected, not run"


def test_cancelling_rejects_the_queue(armed, tmp_path):
    target = tmp_path / "new.txt"
    client = armed(
        [Completion(text="1. write it", model="scripted"), _write_call(target)]
    )
    with client:
        started = client.post("/runs", json={"goal": "write a file"}).json()
        body = client.post(f"/runs/{started['id']}/cancel").json()

    assert body["status"] == "cancelled"
    assert body["awaiting"] == 0
    assert not target.exists()


def test_runs_can_be_listed_and_filtered(armed):
    client = armed(
        [
            Completion(text="1. look", model="scripted"),
            Completion(text="1. look", model="scripted"),
        ]
    )
    with client:
        client.post("/runs", json={"goal": "the first goal"})
        client.post("/runs", json={"goal": "the second goal"})
        everything = client.get("/runs").json()
        done = client.get("/runs", params={"status": "done"}).json()
        waiting = client.get("/runs", params={"status": "awaiting_approval"}).json()

    assert len(everything) == 2
    assert len(done) == 2
    assert waiting == []


def test_an_unknown_run_is_404(armed):
    client = armed([])
    with client:
        response = client.get("/runs/4242")
    assert response.status_code == 404
    assert response.json()["error"] == "RunNotFoundError"


def test_a_goal_that_is_too_short_is_refused(armed):
    client = armed([])
    with client:
        assert client.post("/runs", json={"goal": "hi"}).status_code == 422


def test_a_run_needs_tools_to_be_enabled_to_write(config, memory, tools, planner):
    """With tools off, a run still plans and reasons - it just cannot act."""
    app = create_app(
        config=config,
        brain=Brain(
            ScriptedAdapter([Completion(text="1. look", model="scripted")]),
            system_prompt="SYS",
        ),
        memory=memory,
        tools=tools,
        planner=planner,
        runs=Runs.in_memory(),
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        body = client.post("/runs", json={"goal": "have a look"}).json()
    assert body["status"] == "done"
    assert body["proposals"] == []


def test_a_conflicting_batch_says_so_over_http(armed, tmp_path):
    """A person reviewing a batch must be told these are versions of one
    change, not two changes."""
    target = tmp_path / "out.txt"
    client = armed(
        [
            Completion(text="1. draft\n2. improve", model="scripted"),
            _write_call(target, "first"),
            Completion(text="drafted", model="scripted"),
            _write_call(target, "second"),
        ]
    )
    with client:
        body = client.post("/runs", json={"goal": "write a summary"}).json()

    assert len(body["conflicts"]) == 1
    first, second = body["proposals"]
    assert first["target"] == str(target)
    assert first["conflicts_with"] == [second["id"]]
    assert second["conflicts_with"] == [first["id"]]


def test_unrelated_writes_report_no_conflict(armed, tmp_path):
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    client = armed(
        [
            Completion(text="1. write a\n2. write b", model="scripted"),
            _write_call(first, "a"),
            Completion(text="wrote a", model="scripted"),
            _write_call(second, "b"),
        ]
    )
    with client:
        body = client.post("/runs", json={"goal": "write two files"}).json()

    assert body["conflicts"] == []
    assert all(p["conflicts_with"] == [] for p in body["proposals"])
