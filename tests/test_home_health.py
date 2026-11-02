"""Exercise the browser's health polling without any network or model calls."""

import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_health_badges_and_timeout():
    code = (
        "async function refreshHealth()"
        + _JS.split("async function refreshHealth()", 1)[1].split(
            "\nrefreshHealth();", 1
        )[0]
    )
    harness = r"""
const assert = require('node:assert/strict');
let timer, shown, response, timedOut = false;
const tile = (...args) => { shown = args; };
const setTimeout = fn => { timer = fn; return 1; };
const clearTimeout = () => {};
const fetch = async (url, {signal}) => {
  assert.equal(url, '/health');
  if (timedOut) return new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(new Error('timeout')));
  });
  return {ok: true, json: async () => response};
};
(async () => {
  for (const state of ['passing', 'failing', 'skipped', 'unknown', 'stale']) {
    response = {checks_state: state, checks_skipped: state === 'skipped' ? 1 : 0};
    await refreshHealth();
    assert.equal(shown[1], state === 'skipped' ? '1 skipped' : state);
    assert.equal(shown[2], state === 'passing' ? '' :
      state === 'failing' ? 'bad' : 'warn');
  }
  response = {};
  await refreshHealth();
  assert.equal(shown[1], 'unknown');
  timedOut = true;
  const pending = refreshHealth();
  timer();
  await pending;
  assert.deepEqual(shown, ['t-checks', 'unavailable', 'bad']);
})().catch(error => { console.error(error); process.exit(1); });
"""
    result = subprocess.run(
        [shutil.which("node"), "-e", code + harness],
        capture_output=True,
        encoding="utf-8",
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
