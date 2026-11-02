"""Browser-side delivery verification keeps retries from duplicating turns."""

import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS


def test_retry_verifies_new_matching_turn_and_preserves_mode():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    helpers = (
        "function countPromptTurns(turns, prompt) {"
        + _JS.split("function countPromptTurns(turns, prompt) {", 1)[1].split(
            "function parseChatStreamFrame(frame) {", 1
        )[0]
    )
    script = (
        r"""
const assert = require('node:assert/strict');
let conversation = 7, uncertainPrompt = 'same prompt';
let uncertainMeta = {prompt:'same prompt', conversationId:7,
  priorMatches:1, deepThink:true};
const UNCERTAIN_KEY = 'uncertain', UNCERTAIN_META_KEY = 'meta';
const sessionStorage = {removeItem() {}};
let turns = [{role:'user',content:'same prompt'}], available = true;
const fetch = async () => ({ok:available, json:async () => turns});
"""
        + helpers
        + r"""
(async () => {
  assert.equal(await checkUncertainDelivery('same prompt'), false);
  assert.equal(uncertainMeta.deepThink, true);
  turns.push({role:'assistant',content:'old answer'});
  assert.equal(await checkUncertainDelivery('same prompt'), false);
  turns.push({role:'user',content:'same prompt'});
  assert.equal(await checkUncertainDelivery('same prompt'), true);
  available = false;
  await assert.rejects(checkUncertainDelivery('same prompt'), /History is unavailable/);
  available = true;
  conversation = 8;
  await assert.rejects(checkUncertainDelivery('same prompt'),
    /cannot be verified safely/);
  conversation = 7;
  clearUncertainDelivery();
  assert.equal(uncertainPrompt, null);
  assert.equal(uncertainMeta, null);
})().catch(error => {console.error(error); process.exit(1)});
"""
    )
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
