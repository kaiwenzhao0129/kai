"""Small executable checks for the home controls and uniform transition."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from kai.backend.home_page import _JS, PAGE


def test_chat_controls_explain_availability_and_offer_history() -> None:
    assert 'id="deep-think" type="submit" disabled' in PAGE
    assert 'id="deep-think-reason" role="status"' in PAGE
    assert 'id="chat-list-toggle"' in PAGE
    assert 'id="chat-list" hidden' in PAGE
    assert "if (deepThink && !(await refreshDeepThink()))" in _JS
    assert "body:JSON.stringify({new_chat:true, preferred_id:chat.id})" in _JS


def test_mood_label_tracks_feed_health_without_faking_sleep() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    helper = _JS.split('let currentActivity = "idle";', 1)[1].split(
        "// -- the quiet tiles", 1
    )[0]
    script = (
        r"""
const assert = require('node:assert/strict');
const moodNode = {textContent:'connecting'};
const signals = [];
const document = {getElementById:() => moodNode,
  documentElement:{style:{setProperty(){}}}};
class CustomEvent {
  constructor(type, options) {
    this.type=type;
    this.detail=options.detail;
  }
}
const window = {dispatchEvent:event => signals.push(event)};
const MOOD_HUE = {neutral:'210 38% 52%',happy:'45 70% 50%'};
let currentActivity = "idle";
"""
        + helper
        + r"""
window.onKaiState({emotion:'happy',activity:'idle'});
assert.equal(mood.textContent,'happy');
window.onKaiLive(false);
assert.equal(mood.textContent,'offline');
window.onKaiState({emotion:'neutral',activity:'idle'});
assert.equal(mood.textContent,'offline','stale frames cannot replace offline');
window.onKaiLive(true);
assert.equal(mood.textContent,'syncing','do not revive a stale mood');
window.onKaiState({emotion:'neutral',activity:'idle'});
assert.equal(mood.textContent,'neutral','fresh state restores the actual mood');
assert.deepEqual(signals.map(event => event.detail.connected),[false,true]);
"""
    )
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_empty_saved_context_has_no_chat_cue() -> None:
    assert "Saved context supplied (${records.length})" in _JS
    assert "They may not have influenced her answer." in _JS
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    helper = _JS.split("const mutedMemoryPrompts = new Set();", 1)[1].split(
        "const memoryReview =", 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
const document = {createElement() {throw Error('unexpected cue')}};
"""
        + helper
        + """
showMemoryContext({}, []);
showMemoryContext({}, undefined);
"""
    )
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_tentative_context_links_to_existing_explicit_review_flow() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    helper = _JS.split("const mutedMemoryPrompts = new Set();", 1)[1].split(
        "const memoryReview =", 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
globalThis.fetch = () => { throw new Error('unexpected memory mutation'); };
function savedSource() { return 'saved'; }
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.listeners = {};
    this.attrs = {}; this.className = ''; this.textContent = ''; this.parent = null; }
  appendChild(child) { child.parent = this; this.children.push(child); }
  append(...children) { children.forEach(child => this.appendChild(child)); }
  setAttribute(name, value) { this.attrs[name] = value; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  click() { this.listeners.click({currentTarget:this}); }
  remove() { this.parent.children = this.parent.children.filter(x => x !== this); }
}
const document = {createElement: tag => new Element(tag),
  querySelectorAll: () => []};
const muted = new Map();
const sessionStorage = {getItem:key => muted.get(key) || null,
  setItem:(key,value) => muted.set(key,value)};
const memoryReview = {open:false};
const memoryStatus = {textContent:''};
let focused = false, tab = null, opened = false;
const memoryToken = {focus() {focused = true;}};
let pendingMemoryReviewId = null;
const mutedMemoryPrompts = new Set();
"""
        + helper
        + """
function selectSettingsTab(value) {tab = value;}
function showSettings() {opened = true;}
const answer = new Element('answer');
showMemoryContext(answer, [
  {id:17,kind:'preference',origin:'inferred',content:'Tentative'},
  {id:18,kind:'preference',origin:'explicit',content:'Confirmed',
    confirmed_at:'2026-10-20T10:00:00Z'}
]);
const checkin = answer.children[0];
const details = answer.children[1];
assert.equal(checkin.className, 'memory-checkin');
assert.match(checkin.children[0].textContent, /tentative note/);
assert.doesNotMatch(checkin.children[0].textContent, /Tentative/,
  'the notice should not expose memory wording outside the disclosure');
const review = checkin.children[1].children[0];
assert.equal(review.textContent, 'Review note');
review.click();
assert.equal(pendingMemoryReviewId, 17);
assert.equal(tab, 2);
assert.equal(opened, true);
assert.equal(memoryReview.open, true);
assert.equal(focused, true);
assert.match(memoryStatus.textContent, /Enter the admin token/);
assert.equal(sessionStorage.getItem('kai.memory-prompt-muted:17'), null,
  'opening review must not count as confirming or dismissing the note');
const afterReview = new Element('answer');
showMemoryContext(afterReview, [{id:17,kind:'preference',origin:'inferred',
  content:'Tentative'}]);
assert.equal(afterReview.children.length, 2,
  'an unresolved note must remain reviewable in this browser tab');
resolveMemoryPrompt(17);
assert.equal(sessionStorage.getItem('kai.memory-prompt-muted:17'), '1');
const resolvedAnswer = new Element('answer');
showMemoryContext(resolvedAnswer, [{id:17,kind:'preference',origin:'inferred',
  content:'Tentative'}]);
assert.equal(resolvedAnswer.children.length, 1);
const laterAnswer = new Element('answer');
showMemoryContext(laterAnswer, [{id:19,kind:'fact',origin:'inferred',
  content:'Another tentative note'}]);
document.querySelectorAll = () => [laterAnswer.children[0]];
laterAnswer.children[0].children[1].children[1].click();
assert.equal(sessionStorage.getItem('kai.memory-prompt-muted:19'), '1');
assert.equal(laterAnswer.children.length, 1);
const confirmedAnswer = new Element('answer');
showMemoryContext(confirmedAnswer, [{id:20,kind:'preference',origin:'explicit',
  confirmed_at:'2026-10-20T10:00:00Z'}]);
assert.equal(confirmedAnswer.children.length, 1,
  'confirmed context should never ask for a second confirmation');
"""
    )
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_builtin_uniform_restores_original_layer_states() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    path = (
        Path(__file__).resolve().parents[1]
        / "src/kai/backend/avatar/wardrobe"
        / "outfits.js"
    )
    source = path.read_text(encoding="utf-8")
    method = source.split("  _showBuiltin(show) {", 1)[1].split(
        "  /** Pull the body", 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
const outfit = {
  builtin: {parts:['apron', 'ribbon']}, _builtinState:null,
  wardrobe: {layerDefs:{apron:{}, ribbon:{}}, _layerOn:{apron:true,ribbon:false},
    _userLayers:new Map(), _setLayer(id,on) { this._layerOn[id]=on; }}
};
outfit._showBuiltin = function(show) {
"""
        + method
        + """
outfit._showBuiltin(false);
assert.deepEqual(outfit.wardrobe._layerOn, {apron:false,ribbon:false});
outfit._showBuiltin(true);
assert.deepEqual(outfit.wardrobe._layerOn, {apron:true,ribbon:false});
assert.equal(outfit._builtinState, null);
assert.equal(outfit.wardrobe._userLayers.size, 0);
"""
    )
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_deep_think_readiness_updates_control() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    source = _JS.split("const deepThinkButton =", 1)[1].split("const chatList =", 1)[0]
    script = (
        """
const assert = require('node:assert/strict');
const control = {disabled:true, title:''}, reason = {textContent:''};
const send = {disabled:false};
const document = {getElementById(id) {
  return id === 'deep-think' ? control : reason;
}, addEventListener() {}};
const window = {addEventListener() {}};
const setInterval = () => {};
let status = {ready:false, reason:'Gaming PC workload is not definitely idle'};
const fetch = async () => ({ok:true, json:async () => status});
const deepThinkButton =
"""
        + source
        + """
(async () => {
  await refreshDeepThink();
  assert.equal(control.disabled, true);
  assert.match(reason.textContent, /busy/);
  status = {ready:false, reason:'Configured Deep Think model is not installed'};
  await refreshDeepThink();
  assert.equal(control.disabled, true);
  assert.match(reason.textContent, /model is unavailable/);
  status = {ready:false, reason:'Gaming PC model endpoint is unavailable'};
  await refreshDeepThink();
  assert.equal(control.disabled, true);
  assert.match(reason.textContent, /unreachable/);
  status = {ready:true, reason:'Gaming PC is idle'};
  await refreshDeepThink();
  assert.equal(control.disabled, false);
  assert.match(reason.textContent, /ready/);
})().catch(e => {console.error(e); process.exit(1)});
"""
    )
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_chat_picker_switches_without_discarding_draft() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    source = _JS.split("const chatList =", 1)[1].split("const deviceControl =", 1)[0]
    script = (
        """
const assert = require('node:assert/strict');
const buttons = [];
const list = {hidden:true, replaceChildren() {buttons.length=0;},
  append(button) {if (button.tag === 'button') buttons.push(button);},
  querySelector() {return buttons[0];}};
const toggle = {setAttribute() {}, focus() {}, addEventListener() {}};
const document = {getElementById(id) {
  return id === 'chat-list' ? list : toggle;
}, createElement(tag) {return {tag,
  setAttribute(name,value) {this[name]=value;}, addEventListener(_, fn) {
  this.click = fn;
}, focus() {}};}};
let conversation=1, pendingActiveId=null, recording=false;
const send={disabled:false}, syncAdopt={hidden:true};
const say={value:'keep this draft'};
const syncReady=Promise.resolve();
let posted;
const fetch=async (url, options) => {
  if (!options?.method) return {ok:true, json:async () => [
    {id:1,title:'First',started_at:'2026-10-27T12:00:00Z',turn_count:1},
    {id:2,title:'Second',started_at:'2026-10-27T13:00:00Z',turn_count:2}]};
  posted=JSON.parse(options.body);
  return {ok:true,json:async () => ({id:posted.preferred_id})};
};
const showServerConversation=async id => {conversation=id;};
const setSyncStatus=() => {};
const chatList =
"""
        + source
        + """
(async () => {
  await openChatList();
  assert.equal(buttons.length,2);
  assert.equal(buttons[0]['aria-current'],'true');
  assert.equal(buttons[1]['aria-current'],'false');
  await buttons[1].click();
  assert.deepEqual(posted,{new_chat:true,preferred_id:2});
  assert.equal(conversation,2);
  assert.equal(say.value,'keep this draft');
  assert.equal(list.hidden,true);
})().catch(e => {console.error(e); process.exit(1)});
"""
    )
    result = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_saved_uniform_look_restores_without_overwriting_new_choice() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    root = Path(__file__).resolve().parents[1]
    module = root / "src/kai/backend/avatar/wardrobe/presets.js"
    script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
(async () => {
  const source = fs.readFileSync(process.argv[1]);
  const {createPresets} = await import('data:text/javascript;base64,' +
    source.toString('base64'));
  function fixture() {
    const state = {ribbon:false, calls:0};
    const api = {listExtras:() => [{id:'ribbon',on:state.ribbon}],
      toggleLayer(id,on) {state[id]=on; state.calls++;}};
    const outfits = new EventTarget();
    Object.assign(outfits,{setId:'uniform', variantId:null, partOn:{},
      sets:{uniform:{parts:{}}}, extras:{}, getState:() => ({extras:{}})});
    return {state, api, outfits};
  }
  const saved = {uniform:{version:1,body:{ribbon:true}}};
  const first = fixture();
  const preset = createPresets({api:first.api,outfits:first.outfits,
    fetchImpl:async () => ({ok:true,json:async () => saved})});
  await preset.ready;
  assert.equal(first.state.ribbon,true);
  assert.equal(first.state.calls,1);

  const second = fixture();
  let finish;
  const pending = new Promise(resolve => {finish=resolve;});
  const delayed = createPresets({api:second.api,outfits:second.outfits,
    fetchImpl:async () => ({ok:true,json:async () => pending})});
  second.api.toggleLayer('ribbon',true);
  finish(saved);
  await delayed.ready;
  assert.equal(second.state.calls,1);
  assert.equal(second.state.ribbon,true);
})().catch(e => {console.error(e);process.exit(1)});
"""
    result = subprocess.run(
        [node, "-e", script, str(module)], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
    avatar = (root / "src/kai/backend/avatar/kai-avatar.js").read_text(encoding="utf-8")
    assert "await rememberOutfit(avatar.outfits" in avatar


def test_uniform_look_restores_after_switch_during_accessory_load() -> None:
    """A pending saved look cannot suppress the next set's restoration."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    module = (
        Path(__file__).resolve().parents[1]
        / "src/kai/backend/avatar/wardrobe/presets.js"
    )
    script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
(async () => {
  const source = fs.readFileSync(process.argv[1]);
  const {createPresets} = await import('data:text/javascript;base64,' +
    source.toString('base64'));
  const outfits = new EventTarget();
  Object.assign(outfits, {setId:'uniform', variantId:null, partOn:{},
    sets:{uniform:{parts:{}}, other:{parts:{}}},
    extras:{pendant:{}}, getState:() => ({extras:{}})});
  let finishAccessory;
  const accessory = new Promise(resolve => { finishAccessory = resolve; });
  outfits.wearExtra = () => accessory;
  const state = {ribbon:false};
  const api = {listExtras:() => [{id:'ribbon',on:state.ribbon}],
    toggleLayer(id,on) {state[id]=on;}};
  const saved = {uniform:{body:{ribbon:false}},
    other:{body:{ribbon:true},accessories:{pendant:'gold'}}};
  const presets = createPresets({api,outfits,
    fetchImpl:async () => ({ok:true,json:async () => saved})});
  await presets.ready;
  const change = id => {
    outfits.setId = id;
    const event = new Event('setchange');
    event.detail = {setId:id};
    outfits.dispatchEvent(event);
  };
  change('other');
  assert.equal(state.ribbon,true);
  change('uniform');
  finishAccessory();
  await new Promise(resolve => setTimeout(resolve,0));
  assert.equal(state.ribbon,false);
  assert.deepEqual(saved.uniform, {body:{ribbon:false}});
})().catch(e => {console.error(e);process.exit(1)});
"""
    result = subprocess.run(
        [node, "-e", script, str(module)], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
