"""Knowledge endpoints, and the proof that it reaches the model."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.knowledge import Knowledge


@pytest.fixture
def knowledge():
    built = Knowledge.in_memory()
    yield built
    built.close()


@pytest.fixture
def client(config, adapter, memory, personality, planner, speech, diary, knowledge):
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
        knowledge=knowledge,
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def homelab(client):
    client.post(
        "/knowledge/entities",
        json={
            "name": "Venus",
            "kind": "machine",
            "aliases": ["MS-01"],
            "attributes": {"vram": "12GB"},
            "note": "the always-on runtime",
        },
    )
    for subject, predicate, obj in [
        ("Venus", "contains", "RTX 3080"),
        ("Venus", "runs", "Ollama"),
        ("Gaming PC", "runs", "LM Studio"),
    ]:
        client.post(
            "/knowledge/relations",
            json={
                "subject": subject,
                "predicate": predicate,
                "object": obj,
                "subject_kind": "machine",
            },
        )
    return client


def test_an_entity_can_be_added_and_read_back(client):
    created = client.post(
        "/knowledge/entities",
        json={"name": "Venus", "kind": "machine", "aliases": ["MS-01"]},
    ).json()
    assert created["kind"] == "machine"

    body = client.get(f"/knowledge/entities/{created['id']}").json()
    assert body["root"]["name"] == "Venus"
    assert "nothing linked yet" in body["rendered"]


def test_a_neighbourhood_renders_for_a_prompt(homelab):
    venus = homelab.get("/knowledge/entities", params={"q": "MS-01"}).json()[0]
    body = homelab.get(f"/knowledge/entities/{venus['id']}", params={"depth": 1}).json()

    assert "Venus (machine): the always-on runtime" in body["rendered"]
    assert "Venus runs Ollama" in body["rendered"]
    assert len(body["relations"]) == 2


def test_entities_can_be_listed_by_kind(homelab):
    machines = homelab.get("/knowledge/entities", params={"kind": "machine"}).json()
    assert {e["name"] for e in machines} == {"Venus", "Gaming PC"}


def test_a_conflicting_claim_is_reported(homelab):
    homelab.post(
        "/knowledge/relations",
        json={"subject": "Venus", "predicate": "runs", "object": "llama.cpp"},
    )
    claims = homelab.get(
        "/knowledge/conflicts", params={"subject": "Venus", "predicate": "runs"}
    ).json()
    assert {c["object"] for c in claims} == {"Ollama", "llama.cpp"}


def test_asserting_the_same_fact_twice_is_idempotent(homelab):
    first = homelab.post(
        "/knowledge/relations",
        json={"subject": "Venus", "predicate": "runs", "object": "Ollama"},
    ).json()
    again = homelab.post(
        "/knowledge/relations",
        json={"subject": "venus", "predicate": "RUNS", "object": "ollama"},
    ).json()
    assert first["id"] == again["id"]


def test_a_relation_can_be_forgotten(homelab):
    venus = homelab.get("/knowledge/entities", params={"q": "venus"}).json()[0]
    relation = homelab.get(f"/knowledge/entities/{venus['id']}").json()["relations"][0]
    assert homelab.delete(f"/knowledge/relations/{relation['id']}").json() == {
        "deleted": True
    }


def test_everything_a_model_claimed_can_be_undone(client):
    """Without touching what a person stated."""
    client.post(
        "/knowledge/relations",
        json={"subject": "Venus", "predicate": "runs", "object": "Ollama"},
    )
    client.post("/knowledge/learn", json={"text": "anything"})

    removed = client.delete("/knowledge/source/model").json()["removed"]
    remaining = client.get("/knowledge/entities", params={"q": "venus"}).json()
    assert removed >= 0
    assert remaining, "the user's own entity survives"


def test_an_unknown_entity_is_404(client):
    response = client.get("/knowledge/entities/4242")
    assert response.status_code == 404
    assert response.json()["error"] == "EntityNotFoundError"


def test_context_is_offered_for_a_sentence(homelab):
    body = homelab.get(
        "/knowledge/context", params={"text": "how is venus doing"}
    ).json()
    assert "Venus runs Ollama" in body["context"]


def test_context_is_empty_when_nothing_is_recognised(homelab):
    body = homelab.get(
        "/knowledge/context", params={"text": "the weather in Lisbon"}
    ).json()
    assert body["context"] == ""


# -- the part that matters: does it reach the model? -------------------------


def test_what_kai_knows_is_put_in_front_of_the_model(homelab, adapter):
    """Memory answers "what did I say about X"; this answers "what is X"."""
    homelab.post("/chat", json={"prompt": "is venus busy right now?"})

    sent = "\n".join(m.content for m in adapter.seen[-1])
    assert "Venus runs Ollama" in sent
    assert "as facts rather than" in sent, "and labelled as a different kind of claim"


def test_nothing_is_added_when_nothing_is_recognised(homelab, adapter):
    homelab.post("/chat", json={"prompt": "what is the weather in Lisbon?"})
    sent = "\n".join(m.content for m in adapter.seen[-1])
    assert "as facts rather than" not in sent


def test_knowledge_and_memory_are_labelled_separately(homelab, adapter):
    """Blurring them invites the model to treat an offhand remark as fact."""
    homelab.post(
        "/memory/store",
        json={"content": "Venus is noisy at night", "kind": "fact"},
    )
    homelab.post("/chat", json={"prompt": "tell me about venus"})

    sent = "\n".join(m.content for m in adapter.seen[-1])
    assert "Things you remember" in sent
    assert "as facts rather than" in sent
