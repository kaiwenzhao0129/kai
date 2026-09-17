"""Node endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.nodes import Node, Probe, Registry, Runtime
from kai.nodes.models import Model


@pytest.fixture
def registry():
    """One local node up, one remote node down - the measured normal case."""

    def prober(runtime, base_url, timeout):
        if "venus" in base_url:
            return Probe(
                ok=True,
                latency_ms=1.4,
                models=(Model(name="qwen3:14b", capabilities=("completion", "tools")),),
            )
        return Probe(ok=False, error="unreachable: Connection refused")

    return Registry(
        [
            Node(
                name="venus",
                base_url="http://venus:11434",
                runtime=Runtime.OLLAMA,
                role="always-on runtime",
            ),
            Node(
                name="gaming-pc",
                base_url="http://gaming:1234",
                runtime=Runtime.LM_STUDIO,
                role="heavy batch",
            ),
        ],
        prober=prober,
    )


@pytest.fixture
def client(
    config, adapter, memory, tools, personality, planner, speech, diary, registry
):
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        nodes=registry,
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_a_caller_can_see_what_the_router_sorts_on():
    """`vram_bytes` reaches the response.

    Module 12 ranks a cold model behind a resident one and, between two cold
    ones, prefers the node holding less. Both numbers come off the probe, and a
    decision made on a number no caller can see is a decision nobody can check -
    which is how the live registry reported `vram=0.00 GB` for a node holding
    10.41 GB on the day the term shipped.
    """
    from kai.backend.schemas import NodeModel

    field = NodeModel.model_fields["vram_bytes"]
    assert field is not None

    rendered = NodeModel(name="qwen3:14b", loaded=True, vram_bytes=10_413_995_457)
    assert rendered.model_dump()["vram_bytes"] == 10_413_995_457


def test_listing_does_not_probe(client, registry):
    """A status page that health-checks the world on every render turns a dead
    node into a slow page."""
    body = client.get("/nodes").json()
    assert {n["status"] for n in body} == {"unknown"}
    assert all(n["models"] == [] for n in body)


def test_refreshing_reports_both_the_living_and_the_dead(client):
    body = {n["name"]: n for n in client.post("/nodes/refresh").json()}

    assert body["venus"]["status"] == "online"
    assert body["venus"]["latency_ms"] == 1.4
    assert body["venus"]["last_seen"] is not None
    assert body["venus"]["models"][0]["capabilities"] == ["completion", "tools"]

    assert body["gaming-pc"]["status"] == "offline"
    assert "Connection refused" in body["gaming-pc"]["error"]
    assert body["gaming-pc"]["last_seen"] is None


def test_the_living_node_is_listed_first(client):
    client.post("/nodes/refresh")
    assert [n["name"] for n in client.get("/nodes").json()] == ["venus", "gaming-pc"]


def test_one_node_can_be_refreshed_alone(client):
    body = client.post("/nodes/refresh", params={"name": "venus"}).json()
    assert [n["name"] for n in body] == ["venus"]
    assert client.get("/nodes/gaming-pc").json()["status"] == "unknown"


def test_reading_one_node(client):
    client.post("/nodes/refresh")
    body = client.get("/nodes/venus").json()
    assert body["runtime"] == "ollama"
    assert body["role"] == "always-on runtime"


def test_an_unknown_node_is_404(client):
    response = client.get("/nodes/mars")
    assert response.status_code == 404
    assert response.json()["error"] == "NodeNotFoundError"


def test_status_counts_how_many_are_there(client):
    before = client.get("/status").json()
    assert before["nodes"] == 2
    assert before["nodes_present"] == 0, "nothing probed yet"

    client.post("/nodes/refresh")
    after = client.get("/status").json()
    assert after["nodes"] == 2
    assert after["nodes_present"] == 1, "one up, one unreachable"


def test_a_dead_node_does_not_break_the_backend(client):
    """The property the module exists for."""
    client.post("/nodes/refresh")
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/status").status_code == 200
