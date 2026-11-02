"""Saved context is relevant, labeled, and optional when storage fails."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from kai.backend.context import ContextBuilder
from kai.backend.home_page import _JS, PAGE
from kai.memory import Kind


def _events(text: str) -> list[tuple[str, dict]]:
    events = []
    for frame in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in frame.splitlines() if ": " in line)
        if "event" in lines:
            events.append((lines["event"], json.loads(lines.get("data", "{}"))))
    return events


def test_topical_memory_metadata_does_not_list_unrelated_details(client, memory):
    relevant = memory.store(
        "The user prefers oolong tea in the morning.", kind=Kind.FACT, source="api"
    )
    memory.store("The user's camera is beside the monitor.", source="api")

    body = client.post("/chat", json={"prompt": "Tell me about my oolong tea"}).json()
    assert [item["id"] for item in body["memory_context"]] == [relevant.id]
    assert body["memory_context"][0]["origin"] == "explicit"
    assert "camera" not in str(body["memory_context"])

    stream = _events(
        client.post("/chat/stream", json={"prompt": "Tell me about my oolong tea"}).text
    )
    assert stream[-1][0] == "done"
    assert stream[-1][1]["memory_context"][0]["id"] == relevant.id


def test_greeting_and_unrelated_question_do_not_expose_saved_context(client, memory):
    memory.store(
        "The user prefers oolong tea in the morning.",
        kind=Kind.PREFERENCE,
        source="user",
    )
    memory.store(
        "The user's camera is beside the monitor.", kind=Kind.FACT, source="user"
    )
    for prompt in (
        "hi",
        "Hello, Kai!",
        "Hi Kai, how are you?",
        "Hey, what's up?",
        "Good afternoon, Kai.",
        "How's your day?",
        "What is two plus two?",
    ):
        response = client.post("/chat", json={"prompt": prompt}).json()
        assert response["memory_context"] == []
        assert response["recalled"] == 0
    stream = _events(
        client.post("/chat/stream", json={"prompt": "Hi Kai, how are you?"}).text
    )
    assert stream[-1][0] == "done"
    assert stream[-1][1]["memory_context"] == []


def test_greeting_with_a_real_topic_still_recalls_it(client, memory):
    relevant = memory.store(
        "The user's camera is beside the monitor.", kind=Kind.FACT, source="user"
    )
    for prompt in ("Hi Kai, where is my camera?", "Hello, let's discuss the camera"):
        response = client.post("/chat", json={"prompt": prompt}).json()
        assert [item["id"] for item in response["memory_context"]] == [relevant.id]


def test_relevant_memory_is_still_available_after_unrelated_turn(client, memory):
    relevant = memory.store(
        "The user prefers oolong tea in the morning.", kind=Kind.FACT, source="user"
    )
    client.post("/chat", json={"prompt": "hi"})
    response = client.post("/chat", json={"prompt": "What tea do I prefer?"}).json()
    assert [item["id"] for item in response["memory_context"]] == [relevant.id]


def test_inference_is_tentative_and_correction_and_forgetting_change_recall(
    client, memory, adapter
):
    inferred = memory.store(
        "The user may prefer green tea.",
        kind=Kind.FACT,
        source="conversation:42",
        inferred=True,
    )
    first = client.post("/chat", json={"prompt": "Do I prefer green tea?"}).json()
    assert first["memory_context"][0]["origin"] == "inferred"
    assert "An inferred item is tentative" in adapter.seen[-1][-2].content

    corrected = client.put(
        f"/memory/{inferred.id}", json={"content": "The user prefers oolong tea."}
    ).json()
    assert corrected["confirmed_at"] is not None
    next_turn = client.post("/chat", json={"prompt": "What tea do I prefer?"}).json()
    assert next_turn["memory_context"][0]["origin"] == "explicit correction"
    assert next_turn["memory_context"][0]["content"] == "The user prefers oolong tea."
    assert client.delete(f"/memory/{inferred.id}").status_code == 204
    after = client.post("/chat", json={"prompt": "What tea do I prefer?"}).json()
    assert after["memory_context"] == []
    assert "green tea" not in str(client.get("/memory/export").json())


def test_memory_store_failure_is_reported_without_a_false_context_cue():
    class BrokenMemory:
        def recall(self, **kwargs):
            raise OSError("storage offline")

        def context_for(self, *args, **kwargs):
            raise OSError("storage offline")

        def search_turns_hybrid(self, *args, **kwargs):
            raise OSError("storage offline")

    builder = ContextBuilder(memory=BrokenMemory())
    block, count, degraded = builder.recall("What tea do I prefer?")
    assert count == 0
    assert builder.saved_records == ()
    assert "memory" in degraded
    assert block is not None and "could not" in block.lower()


def test_private_review_keeps_bearer_token_out_of_browser_storage():
    assert 'id="memory-review"' in PAGE
    assert 'id="memory-token" type="password"' in PAGE
    assert 'id="memory-status" role="status" aria-live="polite"' in PAGE
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    helpers = (
        "function memoryHeaders() {"
        + _JS.split("function memoryHeaders() {", 1)[1].split(
            "function renderMemoryReview(records) {", 1
        )[0]
    )
    script = (
        r"""
const assert = require('node:assert/strict');
const memoryToken = {value:''};
let sent;
const fetch = async (path, options) => {
  sent = {path, options}; return {ok:true, status:200};
};
"""
        + helpers
        + r"""
(async () => {
  assert.throws(memoryHeaders, /admin token/);
  memoryToken.value = 'secret';
  await memoryRequest('/memory/export');
  assert.equal(sent.options.headers.Authorization, 'Bearer secret');
  assert.equal(sent.path, '/memory/export');
  assert.equal(/localStorage|sessionStorage/.test(memoryHeaders.toString()), false);
})().catch(error => {console.error(error); process.exit(1)});
"""
    )
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_same_day_and_new_chat_controls_remain_present():
    assert 'const CHAT_DAY_KEY = "kai.active-conversation-day";' in _JS
    assert "body: JSON.stringify({ new_chat: true })" in _JS
