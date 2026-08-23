"""Memory endpoints, including the brain-as-summariser composition."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain


def test_store_and_search_round_trip(client) -> None:
    stored = client.post(
        "/memory/store",
        json={"content": "The host has an RTX 3080", "kind": "fact", "importance": 4},
    )
    assert stored.status_code == 200
    assert stored.json()["kind"] == "fact"

    found = client.post("/memory/search", json={"query": "3080"}).json()
    assert [r["content"] for r in found] == ["The host has an RTX 3080"]


def test_store_is_idempotent(client) -> None:
    body = {"content": "Prefers concise answers", "kind": "preference"}
    first = client.post("/memory/store", json=body).json()
    second = client.post("/memory/store", json=body).json()
    assert first["id"] == second["id"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"content": "ab"},
        {"content": "valid content", "kind": "nonsense"},
        {"content": "valid content", "importance": 9},
    ],
)
def test_invalid_store_rejected(client, payload) -> None:
    assert client.post("/memory/store", json=payload).status_code == 422


def test_forget_then_gone(client) -> None:
    stored = client.post("/memory/store", json={"content": "temporary fact"}).json()
    assert client.delete(f"/memory/{stored['id']}").status_code == 204
    assert client.post("/memory/search", json={"query": "temporary"}).json() == []


def test_forgetting_unknown_memory_is_404_shaped(client) -> None:
    """MemoryNotFoundError maps through the shared error handler."""
    response = client.delete("/memory/99999")
    assert response.status_code >= 400
    assert response.json()["error"] == "MemoryNotFoundError"


def test_recall_orders_by_importance(client) -> None:
    client.post("/memory/store", json={"content": "minor thing", "importance": 1})
    client.post(
        "/memory/store",
        json={"content": "crucial preference", "kind": "preference", "importance": 5},
    )
    top = client.get("/memory/recall?limit=1").json()
    assert top[0]["content"] == "crucial preference"


def test_status_counts_memories(client) -> None:
    assert client.get("/status").json()["memories"] == 0
    client.post("/memory/store", json={"content": "a stored fact"})
    assert client.get("/status").json()["memories"] == 1


# -- conversations ------------------------------------------------------------


def test_conversation_turns_round_trip(client) -> None:
    conversation = client.post("/memory/conversations").json()
    client.post(
        f"/memory/conversations/{conversation['id']}/turns",
        json={"role": "user", "content": "hello"},
    )
    client.post(
        f"/memory/conversations/{conversation['id']}/turns",
        json={"role": "assistant", "content": "hi"},
    )
    turns = client.get(f"/memory/conversations/{conversation['id']}/turns").json()
    assert [(t["role"], t["content"]) for t in turns] == [
        ("user", "hello"),
        ("assistant", "hi"),
    ]


def test_turn_on_unknown_conversation_errors(client) -> None:
    response = client.post(
        "/memory/conversations/9999/turns",
        json={"role": "user", "content": "hi"},
    )
    assert response.json()["error"] == "MemoryNotFoundError"


def test_invalid_role_rejected(client) -> None:
    conversation = client.post("/memory/conversations").json()
    response = client.post(
        f"/memory/conversations/{conversation['id']}/turns",
        json={"role": "wizard", "content": "hi"},
    )
    assert response.status_code == 422


# -- the composition ----------------------------------------------------------


def test_summarise_uses_the_brain(client, adapter) -> None:
    """The backend joins brain and memory; neither imports the other."""
    adapter.reply = "They discussed the GPU."
    conversation = client.post("/memory/conversations").json()
    client.post(
        f"/memory/conversations/{conversation['id']}/turns",
        json={"role": "user", "content": "how much VRAM?"},
    )
    client.post(
        f"/memory/conversations/{conversation['id']}/turns",
        json={"role": "assistant", "content": "12 GB"},
    )

    summary = client.post(
        "/memory/summarise", json={"conversation_id": conversation["id"]}
    ).json()

    assert summary["kind"] == "summary"
    assert summary["content"] == "They discussed the GPU."
    assert summary["source"] == f"conversation:{conversation['id']}"

    # The brain was given the transcript, not the raw prompt alone.
    sent = adapter.seen[-1][-1].content
    assert "user: how much VRAM?" in sent
    assert "assistant: 12 GB" in sent


def test_summarising_empty_conversation_is_422_not_500(client) -> None:
    """A meaningless-but-well-typed request is the client's fault."""
    conversation = client.post("/memory/conversations").json()
    response = client.post(
        "/memory/summarise", json={"conversation_id": conversation["id"]}
    )
    assert response.status_code == 422
    assert response.json()["error"] == "ValueError"
    assert "no turns" in response.json()["detail"]


# --- semantic recall wiring --------------------------------------------------


def _config_with_data_dir(config, tmp_path):
    return replace(config, memory=replace(config.memory, path=tmp_path / "memory.db"))


def test_memory_gets_the_brains_embedder(config, tmp_path, adapter) -> None:
    """Memory must not import the brain, so the backend does the wiring —
    exactly as it already does for the summariser."""
    adapter.embed_model = "embed-model"
    adapter.embed = lambda texts: [[0.1, 0.2] for _ in texts]

    app = create_app(
        config=_config_with_data_dir(config, tmp_path),
        brain=Brain(adapter, system_prompt="S"),
    )
    with TestClient(app):
        assert app.state.memory.semantic is True
    app.state.memory.close()


def test_memory_stays_lexical_without_an_embedding_model(
    config, tmp_path, adapter
) -> None:
    """The default. Recall is exactly what it was before."""
    app = create_app(
        config=_config_with_data_dir(config, tmp_path),
        brain=Brain(adapter, system_prompt="S"),
    )
    with TestClient(app):
        assert app.state.memory.semantic is False
    app.state.memory.close()
