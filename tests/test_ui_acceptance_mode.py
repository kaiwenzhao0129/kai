"""The guided UI check remains a local, resumable observation tool."""

import shutil
import subprocess
from pathlib import Path

import pytest

from kai.backend.home_page import PAGE

SOURCE = (
    Path(__file__).parents[1] / "src/kai/backend/avatar/ui-check.js"
).read_text(encoding="utf-8")


def _run_node(script: str) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    result = subprocess.run(
        [node, "--input-type=module", "-"],
        input=SOURCE + "\n" + script,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_ui_check_state_resume_and_privacy():
    _run_node(
        """
import assert from 'node:assert/strict';
const data = new Map();
const storage={getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v)};
let state=readUiCheck(storage,'2026-10-15T01:00:00Z');
assert.equal(state.index,0);
assert.equal(UI_CHECK_STEPS.length,13);
state=markUiCheck(state,'portrait','pass','private observation',
  '2026-10-15T01:01:00Z',uiCheckViewport(800,1280));
state=markUiCheck(state,'voice','unavailable','a mic detail',
  '2026-10-15T01:02:00Z',uiCheckViewport(1280,800));
state.index=7;
storage.setItem(UI_CHECK_KEY,JSON.stringify(state));
const resumed=readUiCheck(storage);
assert.equal(resumed.index,7);
assert.equal(resumed.results.portrait.status,'pass');
assert.equal(resumed.results.portrait.viewport.orientation,'portrait');
assert.equal(resumed.results.voice.viewport.orientation,'landscape');
const summary=uiCheckSummary(resumed);
assert(summary.includes('800×1280 portrait'));
assert(summary.includes('1280×800 landscape'));
assert(summary.includes('Not available'));
assert(!summary.includes('private observation'));
assert(!summary.includes('a mic detail'));
assert.deepEqual([...data.keys()],[UI_CHECK_KEY]);
assert.equal(markUiCheck(state,'portrait','invalid','',null,null),state);
storage.setItem(UI_CHECK_KEY,'broken json');
assert.equal(readUiCheck(storage).index,0);
const blocked={getItem(){throw Error('blocked')},setItem(){throw Error('blocked')}};
assert.equal(readUiCheck(blocked).index,0);
"""
    )


def test_ui_check_mount_records_choices_navigation_and_finish_locally():
    _run_node(
        """
import assert from 'node:assert/strict';
const data=new Map(), writes=[];
const storage={getItem:k=>data.get(k)||null,
  setItem(k,v){writes.push(k);data.set(k,v)}};
const nodes=new Map();
const make=(id,dataset={})=>({id,dataset,events:{},value:'',hidden:false,
  disabled:false,textContent:'',attributes:{},
  addEventListener(k,f){this.events[k]=f},
  setAttribute(k,v){this.attributes[k]=v},
  focus(){globalThis.focused=id},click(){this.events.click?.()},
  scrollIntoView(){globalThis.scrolled=true}});
for(const id of ['ui-check-title','ui-check-progress','ui-check-action',
  'ui-check-expect','ui-check-note','ui-check-done-at','ui-check-back',
  'ui-check-next','ui-check-try','ui-check-finish','ui-check-finished',
  'ui-check-summary','ui-check-message','ui-check-copy','ui-check-download',
  'ui-check-resume','settings-close']) nodes.set(id,make(id));
let closed=0;nodes.get('settings-close').events.click=()=>closed++;
const choices=UI_CHECK_RESULTS.map(status=>make(status,{uiCheckResult:status}));
let copied='', downloaded=false, revoked=false;
const documentRef={getElementById:id=>nodes.get(id),
  querySelectorAll:()=>choices,
  body:{append(){}},
  createElement:()=>({click(){downloaded=true},remove(){}})};
const windowRef={innerWidth:800,innerHeight:1280,
  navigator:{clipboard:{async writeText(text){copied=text}}},
  URL:{createObjectURL:()=> 'blob:local',revokeObjectURL:()=>{revoked=true}},
  setTimeout:fn=>fn()};
mountUiCheck({documentRef,storage,windowRef});
assert.equal(nodes.get('ui-check-title').textContent,'Portrait home');
choices[0].click();
assert.equal(readUiCheck(storage).results.portrait.status,'pass');
assert.equal(readUiCheck(storage).results.portrait.viewport.width,800);
nodes.get('ui-check-next').click();
assert.equal(readUiCheck(storage).index,1);
assert.equal(globalThis.focused,'ui-check-title');
choices[1].click();
nodes.get('ui-check-note').value='do not export me';
nodes.get('ui-check-note').events.input();
nodes.get('ui-check-back').click();
assert.equal(readUiCheck(storage).results.landscape.note,'do not export me');
nodes.get('ui-check-try').click();assert.equal(closed,1);
nodes.get('ui-check-finish').click();
assert(readUiCheck(storage).finishedAt);
assert(!nodes.get('ui-check-summary').textContent.includes('do not export me'));
await nodes.get('ui-check-copy').events.click();
assert(copied.includes('Kai UI check — local browser results'));
assert(!copied.includes('do not export me'));
nodes.get('ui-check-download').click();
assert(downloaded && revoked);
nodes.get('ui-check-resume').click();
assert.equal(readUiCheck(storage).finishedAt,null);
assert(writes.every(key=>key===UI_CHECK_KEY));
"""
    )


def test_ui_check_is_read_only_of_devices_and_accessible_in_settings():
    assert 'id="settings-tab-check"' in PAGE
    assert 'aria-labelledby="settings-tab-check"' in PAGE
    assert 'id="ui-check-copy"' in PAGE
    assert 'id="ui-check-download"' in PAGE
    assert 'id="ui-check-back"' in PAGE
    assert 'id="ui-check-next"' in PAGE
    assert 'id="ui-check-finish"' in PAGE
    assert "fetch(" not in SOURCE
    assert "getUserMedia" not in SOURCE
    assert "MediaRecorder" not in SOURCE
    assert "camera-mode" not in SOURCE
    assert "presence-correction" not in SOURCE
    assert "chat-toggle" not in SOURCE


def test_ui_check_script_serves_with_the_home_page(client):
    page = client.get("/")
    assert page.status_code == 200
    assert 'from "/avatar/ui-check.js"' in page.text
    script = client.get("/avatar/ui-check.js")
    assert script.status_code == 200
    assert script.headers["cache-control"] == "no-cache"
    assert "mountUiCheck" in script.text
