"""Route endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.nodes import Model, Node, Probe, Registry, Runtime

QWEN = Model(
    name="qwen3:14b",
    capabilities=("completion", "tools", "thinking"),
    context_tokens=40960,
)
EMBED = Model(
    name="embeddinggemma:latest", capabilities=("embedding",), context_tokens=2048
)


@pytest.fixture
def registry():
    """One node up, one at another site - the measured normal case."""

    def prober(runtime, base_url, timeout):
        if "venus" in base_url:
            return Probe(ok=True, latency_ms=17.0, models=(QWEN, EMBED))
        return Probe(ok=False, error="unreachable")

    built = Registry(
        [
            Node(name="venus", base_url="http://venus:11434", runtime=Runtime.OLLAMA),
            Node(
                name="gaming-pc",
                base_url="http://gaming:1234",
                runtime=Runtime.LM_STUDIO,
            ),
        ],
        prober=prober,
    )
    built.refresh()
    return built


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


def test_a_chat_task_routes_to_the_chat_model(client):
    body = client.post("/route", json={"kind": "chat"}).json()
    assert body["chosen"]["model"] == "qwen3:14b"
    assert body["chosen"]["node"] == "venus"
    assert body["chosen"]["reason"]


def test_an_embedding_task_routes_to_the_embedding_model(client):
    body = client.post("/route", json={"kind": "embedding"}).json()
    assert body["chosen"]["model"] == "embeddinggemma:latest"


def test_an_unservable_task_reports_null_not_a_guess(client):
    body = client.post("/route", json={"kind": "vision"}).json()
    assert body["chosen"] is None
    assert body["alternatives"] == []


def test_nothing_is_sent_anywhere(client, registry):
    """The endpoint decides. It must not probe or call."""
    before = registry.get("venus").last_seen
    client.post("/route", json={"kind": "chat"})
    assert registry.get("venus").last_seen == before


def test_a_pinned_model_is_checked(client):
    ok = client.post("/route", json={"kind": "chat", "model": "qwen3"}).json()
    assert ok["chosen"]["model"] == "qwen3:14b"
    missing = client.post("/route", json={"kind": "chat", "model": "llama4"}).json()
    assert missing["chosen"] is None


def test_a_context_that_does_not_fit_is_refused(client):
    body = client.post("/route", json={"kind": "chat", "context_tokens": 200000}).json()
    assert body["chosen"] is None


def test_capabilities_reports_what_is_reachable_now(client):
    body = client.get("/route/capabilities").json()
    assert body["chat"] is True
    assert body["embedding"] is True
    assert body["vision"] is False


def test_an_unknown_kind_is_refused(client):
    assert client.post("/route", json={"kind": "telepathy"}).status_code == 422


def test_the_offline_node_never_appears(client):
    for kind in ("chat", "coding", "reasoning", "classification"):
        body = client.post("/route", json={"kind": kind}).json()
        names = [body["chosen"]["node"]] + [a["node"] for a in body["alternatives"]]
        assert "gaming-pc" not in names
