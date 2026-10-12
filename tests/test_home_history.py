"""Execute the page's history code, including delayed fetches, in Node."""

import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node")
HISTORY = _JS.split("const CHAT_ID_KEY =", 1)[1].split("// A persona switch", 1)[0]
HARNESS = r"""
const assert = require('node:assert/strict');
const values = new Map();
const localStorage = {
  getItem: k => values.get(k) ?? null,
  setItem: (k, v) => values.set(k, v),
  removeItem: k => values.delete(k),
};
const lines = [];
const handlers = {};
const controls = {
  log: {replaceChildren: () => { lines.length = 0; }},
  say: {focus() {}}, send: {disabled: false},
  'new-chat': {addEventListener: (_, fn) => { handlers.newChat = fn; }},
};
const document = {
  getElementById: id => controls[id], createElement: () => ({}),
};
const bubble = (role, text) => lines.push([role, text]);
const voice = {stop() {}};
const recording = false;
let resolveFetch, rejectFetch;
const calls = [];
const fetch = url => {
  calls.push(url);
  return new Promise((resolve, reject) => {
    resolveFetch = resolve; rejectFetch = reject;
  });
};
values.set('kai.active-conversation', '12');
values.set('kai.active-conversation-day', localDay());
"""


@pytest.mark.parametrize(
    "setup,scenario",
    [
        (
            "",
            """
          resolveFetch({ok: true,
            json: async () => [{role: 'user', content: 'hello'}]});
          await historyReady;
          assert.deepEqual(lines, [['you', 'hello']]);
          assert.equal(await conversationId(), 12);
          assert.equal(calls.length, 1);
        """,
        ),
        (
            "",
            """
          handlers.newChat();
          resolveFetch({ok: true, json: async () => [{role: 'user', content: 'old'}]});
          await historyReady;
          assert.equal(conversation, null);
          assert.equal(values.has(CHAT_ID_KEY), false);
          assert.deepEqual(lines, []);
        """,
        ),
        (
            "",
            """
          let finishBody;
          resolveFetch({ok: true, json: () => new Promise(r => { finishBody = r; })});
          await Promise.resolve();
          handlers.newChat();
          finishBody([{role: 'user', content: 'old'}]);
          await historyReady;
          assert.equal(conversation, null);
          assert.deepEqual(lines, []);
        """,
        ),
        (
            "",
            """
          rejectFetch(new Error('offline'));
          await historyReady;
          assert.equal(values.get(CHAT_ID_KEY), '12');
          assert.equal(await conversationId(), 12);
          assert.match(lines[0][1], /Reload to retry/);
        """,
        ),
        (
            "",
            """
          resolveFetch({ok: false, status: 404});
          await historyReady;
          assert.equal(conversation, null);
          assert.equal(values.has(CHAT_ID_KEY), false);
        """,
        ),
        (
            "values.set('kai.active-conversation-day', '2000-01-01');",
            """
          await historyReady;
          assert.equal(calls.length, 0);
          assert.equal(conversation, null);
        """,
        ),
        (
            "values.set('kai.active-conversation', '-1');",
            """
          await historyReady;
          assert.equal(calls.length, 0);
          assert.equal(conversation, null);
        """,
        ),
    ],
)
def test_history(setup, scenario):
    script = HARNESS + setup + "\nconst CHAT_ID_KEY =" + HISTORY
    script += (
        "\n(async () => {"
        + scenario
        + "})().catch(e => { console.error(e); process.exit(1); });"
    )
    result = subprocess.run(
        [NODE, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
