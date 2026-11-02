"""Exercise the page's real Web Audio queue with mocked synthesis and output."""

import shutil
import subprocess

import pytest

from kai.backend.home_page import _JS


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_barge_in_cancels_synthesis_and_playback_without_poisoning_next_turn():
    code = _JS.split("const voice = (() => {", 1)[1].split("\n})();", 1)[0]
    harness = r"""
const assert = require('node:assert/strict');
const tick = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => { let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
};
const first = deferred(), cancel = deferred();
const calls = [], sources = [];
let sayCount = 0;
const initialRate = Number(process.argv[1]);
const motionEvents = [];
global.CustomEvent = class { constructor(type) { this.type = type; } };
global.window = {KaiVoiceRate: initialRate,
  dispatchEvent: event => motionEvents.push(event.type)};
global.speaking = () => true;
global.requestAnimationFrame = () => 1;
global.fetch = (url, options) => {
  calls.push(url);
  if (url === '/speech/cancel') return cancel.promise;
  assert.equal(url, '/speech/say');
  sayCount++;
  if (sayCount === 1) {
    options.signal.addEventListener('abort', () => first.reject(Error('aborted')));
    return first.promise;
  }
  return Promise.resolve({ok: true, headers: {get: () => null},
    arrayBuffer: async () => new ArrayBuffer(4)});
};
class Context {
  state = 'running'; destination = {};
  createAnalyser() { return {connect() {}, fftSize: 0, frequencyBinCount: 0}; }
  createBufferSource() {
    const item = {playbackRate: {value: 1}, connect() {},
      start() { sources.push(item); },
      stop() { item.onended?.(); }};
    return item;
  }
  async decodeAudioData() { return {}; }
}
window.AudioContext = Context;
const voice = (() => { VOICE_CODE
})();
(async () => {
  voice.unlock();
  voice.beginTurn('text');
  voice.say('first');
  await tick();
  assert.equal(sayCount, 1);
  voice.stop();                    // during synthesis
  assert.deepEqual(motionEvents, ['kai-motion-cancel']);
  voice.beginTurn('text');
  voice.say('second');
  await tick();
  assert.equal(sayCount, 1, 'new synthesis must wait for cancel ack');
  cancel.resolve({ok: true});
  await tick(); await tick();
  assert.equal(sayCount, 2);
  assert.equal(sources.length, 1);
  assert.equal(sources[0].playbackRate.value, initialRate);
  voice.say('queued');
  await tick();
  voice.stop();                    // during playback, with another WAV queued
  assert.deepEqual(motionEvents, ['kai-motion-cancel', 'kai-motion-cancel']);
  await tick();
  assert.equal(sources.length, 1, 'old queue must not resume');
  voice.beginTurn('text');
  window.KaiVoiceRate = 1.5;
  voice.say('third');
  await tick(); await tick();
  assert.equal(sources.length, 2, 'next turn must speak normally');
  assert.equal(sources[1].playbackRate.value, 1.5);
  voice.endTurn();
  sources[1].stop();
  await tick();
  const timings = window.KaiVoiceTimings.export();
  assert.equal(timings.length, 3);
  assert.ok(timings[2].firstPlaybackMs !== null);
  assert.ok(timings[2].finalPlaybackMs !== null);
})().catch(error => { console.error(error); process.exit(1); });
""".replace("VOICE_CODE", code)
    for rate in (0.85, 1, 1.25, 1.5):
        result = subprocess.run(
            [shutil.which("node"), "-e", harness, str(rate)],
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        assert result.returncode == 0, f"rate {rate}: {result.stderr}"
