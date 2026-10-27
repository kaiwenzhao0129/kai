"""Conversation-aware chat: the server owns history and recalls what it knows."""

from __future__ import annotations


def _conversation(client) -> int:
    return client.post("/memory/conversations").json()["id"]


def test_turns_are_recorded_automatically(client) -> None:
    conversation_id = _conversation(client)
    client.post("/chat", json={"prompt": "hello", "conversation_id": conversation_id})
    turns = client.get(f"/memory/conversations/{conversation_id}/turns").json()
    assert [(t["role"], t["content"]) for t in turns] == [
        ("user", "hello"),
        ("assistant", "a reply"),
    ]


def test_history_is_replayed_to_the_model(client, adapter) -> None:
    """The client sends nothing but a prompt; the server supplies the past."""
    conversation_id = _conversation(client)
    client.post("/chat", json={"prompt": "first", "conversation_id": conversation_id})
    client.post("/chat", json={"prompt": "second", "conversation_id": conversation_id})
    sent = [(m.role, m.content) for m in adapter.seen[-1]]
    assert ("user", "first") in sent
    assert ("assistant", "a reply") in sent
    assert sent[-1] == ("user", "second")


def test_sending_both_conversation_and_history_is_rejected(client) -> None:
    """Ambiguity about who owns history is worse than an error."""
    conversation_id = _conversation(client)
    response = client.post(
        "/chat",
        json={
            "prompt": "hi",
            "conversation_id": conversation_id,
            "history": [{"role": "user", "content": "stale"}],
        },
    )
    assert response.status_code == 422
    assert "not both" in response.json()["detail"]


def test_client_supplied_history_still_works(client, adapter) -> None:
    """A caller with no conversation keeps the old behaviour."""
    client.post(
        "/chat",
        json={
            "prompt": "second",
            "history": [{"role": "user", "content": "first"}],
        },
    )
    assert ("user", "first") in [(m.role, m.content) for m in adapter.seen[-1]]


def test_unknown_conversation_errors(client) -> None:
    response = client.post("/chat", json={"prompt": "hi", "conversation_id": 9999})
    assert response.json()["error"] == "MemoryNotFoundError"


# -- recall -------------------------------------------------------------------


def test_long_term_memories_are_put_in_front_of_the_model(client, adapter) -> None:
    client.post(
        "/memory/store",
        json={
            "content": "Prefers concise answers",
            "kind": "preference",
            "importance": 5,
        },
    )
    body = client.post("/chat", json={"prompt": "explain PCIe"}).json()

    assert body["recalled"] == 1
    messages = adapter.seen[-1]
    # Last thing before the question, so the model reads it as present context
    # rather than as part of its standing instructions.
    recalled = messages[-2]
    assert recalled.role == "system"
    assert "Prefers concise answers" in recalled.content
    # A preference is labelled by its own block rather than by a `(preference)`
    # tag on the line: it stopped riding with the memories, because ranked
    # against them it lost to topical relevance every time.
    assert "How this user explicitly wants answers shaped" in recalled.content
    assert messages[-1].role == "user"


def test_recall_can_be_switched_off(client, adapter) -> None:
    client.post(
        "/memory/store",
        json={"content": "Prefers concise answers", "kind": "preference"},
    )
    body = client.post("/chat", json={"prompt": "explain PCIe", "recall": False}).json()
    assert body["recalled"] == 0
    assert "Prefers concise" not in adapter.seen[-1][0].content


def test_recall_never_enters_the_system_prompt(client, adapter) -> None:
    """Recall reaches the model without touching message[0].

    Position is a performance guarantee, not a style choice. Ollama reuses its
    KV cache only for the longest common prefix of consecutive requests, and
    recall returns different memories for every question. Folded into the
    system prompt it would move the divergence point to the very front of the
    conversation, forcing a full prompt re-evaluation on every single turn -
    a cost that grows with the conversation. Keeping message[0] byte-identical
    is what lets the stable part stay cached.
    """
    client.post("/memory/store", json={"content": "Lives in California"})
    client.post("/chat", json={"prompt": "hi", "system": "Be terse."})

    messages = adapter.seen[-1]
    # Not an equality any more: message[0] also carries today's date, which is
    # the one thing allowed in front of the conversation because it changes
    # once a day rather than once a turn. What must never appear here is the
    # recalled memory, and `test_the_system_prompt_is_identical_across_turns`
    # still holds the byte-identical guarantee this docstring rests on.
    assert messages[0].content.startswith("Be terse.")
    assert "Lives in California" not in messages[0].content
    # A generic greeting has no relevant topic, so no saved memory is added.
    assert all("Lives in California" not in m.content for m in messages)


def test_the_system_prompt_is_identical_across_turns(client, adapter) -> None:
    """The regression guard for the test above.

    Without this, folding recall back into message[0] passes every other test
    in this file - the memories still reach the model, just from a position
    that costs a full prompt evaluation per turn.
    """
    client.post("/memory/store", json={"content": "Lives in California"})
    client.post("/chat", json={"prompt": "where am I?"})
    client.post("/chat", json={"prompt": "something else entirely"})

    first, second = adapter.seen[-2][0], adapter.seen[-1][0]
    assert first.role == second.role == "system"
    assert first.content == second.content


def test_no_memories_means_no_preamble(client, adapter) -> None:
    client.post("/chat", json={"prompt": "hi"})
    assert "Things you remember" not in adapter.seen[-1][0].content


# -- streaming ----------------------------------------------------------------


def _events(text: str) -> list[tuple[str, dict]]:
    import json

    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in lines:
            out.append((lines["event"], json.loads(lines.get("data", "{}"))))
    return out


def test_stream_records_turns_on_success(client) -> None:
    conversation_id = _conversation(client)
    client.post(
        "/chat/stream",
        json={"prompt": "hello", "conversation_id": conversation_id},
    )
    turns = client.get(f"/memory/conversations/{conversation_id}/turns").json()
    assert [t["role"] for t in turns] == ["user", "assistant"]


def test_stream_does_not_record_a_failed_exchange(config, adapter, memory) -> None:
    """A half-answer must not be stored and later replayed as fact."""
    from fastapi.testclient import TestClient

    from kai.backend import create_app
    from kai.brain import Brain
    from kai.errors import AdapterUnavailableError

    conversation = memory.start_conversation()
    adapter.raises = AdapterUnavailableError("down")
    app = create_app(
        config=config, brain=Brain(adapter, system_prompt=""), memory=memory
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        client.post(
            "/chat/stream",
            json={"prompt": "hi", "conversation_id": conversation.id},
        )
    assert memory.history(conversation.id) == []


def test_stream_start_event_reports_recall_count(client) -> None:
    client.post("/memory/store", json={"content": "Prefers concise answers"})
    response = client.post("/chat/stream", json={"prompt": "hi"})
    events = _events(response.text)
    assert events[0][0] == "start"
    assert events[0][1]["recalled"] == 0


def test_stream_rejects_both_history_and_conversation(client) -> None:
    conversation_id = _conversation(client)
    response = client.post(
        "/chat/stream",
        json={
            "prompt": "hi",
            "conversation_id": conversation_id,
            "history": [{"role": "user", "content": "stale"}],
        },
    )
    events = _events(response.text)
    assert events[-1][0] == "error"
    assert events[-1][1]["status"] == 422
