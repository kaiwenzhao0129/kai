"""The browser pause control gates existing chat recall without changing memory."""

import logging
import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS, PAGE
from kai.backend.routes.chat import _assemble
from kai.backend.schemas import ChatRequest
from kai.memory import Kind, Memory
from kai.memory.store import Store


def test_pause_control_persists_and_is_sent_on_typed_and_voice_turns():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    assert 'id="memory-pause"' in PAGE
    control = (
        "const memoryPause = "
        + _JS.split("const memoryPause = ", 1)[1].split("const memoryToken = ", 1)[0]
    )
    script = (
        """
const assert = require('node:assert/strict');
const values = new Map([['kai.memory-pause', 'on']]);
const localStorage = {
  getItem: key => values.get(key) ?? null,
  setItem: (key, value) => values.set(key, value),
};
const box = {checked: false, addEventListener(name, fn) { this.change = fn; }};
const document = {getElementById: () => box};
"""
        + control
        + """
assert.equal(memoryPause.checked, true);
memoryPause.checked = false;
memoryPause.change();
assert.equal(values.get('kai.memory-pause'), 'off');
memoryPause.checked = true;
memoryPause.change();
assert.equal(values.get('kai.memory-pause'), 'on');
"""
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
    assert 'form.append("recall", !memoryPause.checked)' in _JS
    assert "recall: !memoryPause.checked" in _JS


def test_paused_turn_keeps_chat_path_but_omits_saved_memory(memory):
    memory.store("The user enjoys kayaking on weekends.", kind=Kind.FACT)
    prompt = "What do I enjoy on weekends?"
    normal = _assemble(ChatRequest(prompt=prompt), memory)
    paused = _assemble(ChatRequest(prompt=prompt, recall=False), memory)
    assert normal.recalled > 0
    assert paused.recalled == 0
    assert not paused.memory_context
    assert "kayaking" not in (paused.context or "")


def test_memory_logs_do_not_include_stored_text_or_recall_prompt(caplog):
    memory = Memory(
        Store(":memory:"),
        embedder=lambda texts: [(1.0, 0.0) for _ in texts],
        embed_model="test",
    )
    content = "The user enjoys synthetic obsidian gardening on weekends."
    prompt = "Tell me about synthetic obsidian gardening."
    with caplog.at_level(logging.DEBUG, logger="kai.memory"):
        record = memory.store(content, inferred=True, source="conversation:1")
        memory.store(content, inferred=True, source="conversation:2")
        memory.confirm(record.id)
        memory.context_for(prompt)
    assert content not in caplog.text
    assert prompt not in caplog.text
    memory.close()
