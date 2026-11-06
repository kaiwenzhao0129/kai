"""Focused checks for the local settings navigation and prop cancellation."""

import shutil
import subprocess
from pathlib import Path

import pytest

from kai.backend.home_page import _JS, PAGE


def _node(script: str) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    result = subprocess.run(
        [node, "-e", script], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr


def test_settings_tabs_keep_values_and_support_keyboard_navigation():
    code = _JS.split("const settingsTabs = ", 1)[1].split(
        "function setControlLabel", 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
const panels = Array.from({length:5}, (_,i) => ({
  id:'panel-'+i,hidden:i!==1,value:'saved-'+i
}));
const tabs = Array.from({length:5}, (_,i) => ({
  events:{}, tabIndex:i===1?0:-1, selected:i===1?'true':'false',
  getAttribute(k){return k==='aria-controls'?'panel-'+i:null},
  setAttribute(k,v){if(k==='aria-selected')this.selected=v},
  addEventListener(k,f){this.events[k]=f},
  focus(){globalThis.active=i}
}));
const document={
  querySelectorAll:()=>tabs,
  getElementById:(id)=>panels[Number(id.slice(-1))]
};
const settingsPanel={classList:{toggle(){}}};
const settingsTabs = """
        + code
        + """
tabs[1].events.keydown({key:'ArrowRight',preventDefault(){}});
assert.equal(globalThis.active,2);
assert.equal(tabs[2].selected,'true');
assert.equal(panels[1].hidden,true);
assert.equal(panels[2].hidden,false);
tabs[2].events.keydown({key:'End',preventDefault(){}});
assert.equal(globalThis.active,4);
tabs[4].events.keydown({key:'Home',preventDefault(){}});
assert.equal(globalThis.active,0);
tabs[0].events.keydown({key:'ArrowLeft',preventDefault(){}});
assert.equal(globalThis.active,4);
tabs[2].events.click();
assert.equal(tabs[2].selected,'true');
assert.equal(tabs.filter(t=>t.tabIndex===0).length,1);
assert.deepEqual(panels.map(p=>p.value),['saved-0','saved-1','saved-2','saved-3','saved-4']);
"""
    )
    _node(script)


def test_settings_markup_focus_and_selected_hover_keep_contrast():
    for label in ("Look", "Voice &amp; view", "Room", "Kai"):
        assert f">{label}</button>" in PAGE
    for name in ("look", "voice", "room", "kai"):
        assert f'id="settings-tab-{name}"' in PAGE
        assert f'aria-labelledby="settings-tab-{name}"' in PAGE
    assert 'button:not([aria-pressed="true"]):not(:disabled):hover' in PAGE
    assert ".kai-hud header:focus-visible" in PAGE
    assert "settingsOpener.focus()" in _JS
    assert "if (settingsReturnToChat) openChat(true);" in _JS
    assert 'setAttribute("aria-expanded", "false")' in _JS
    assert 'tile("t-nodes", "unavailable", "bad")' in _JS
    assert 'tile("t-memories", "unavailable", "bad")' in _JS
    assert 'voiceState.dataset.state === "unavailable"' in _JS


def test_close_restores_chat_and_focus_to_the_opening_control():
    code = _JS.split("function showSettings(opener, focus) {", 1)[1].split(
        'document.getElementById("settings-open").addEventListener', 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
const shell={chat:true,menu:false,style:{removeProperty(){}},classList:{
  contains(k){return k==='chat-open'?shell.chat:shell.menu},
  add(){shell.menu=true},remove(){shell.menu=false}
}};
const nodes=new Map(['settings-open','wardrobe-open','settings-close'].map(id=>
  [id,{id,attrs:{},setAttribute(k,v){this.attrs[k]=v},focus(){globalThis.focused=id}}]));
const document={getElementById:id=>nodes.get(id)};
const settingsPanel={hidden:true};
const openChat=value=>{shell.chat=value};
const syncSettingsSpace=()=>{};
let cleared=0;
const clearMemoryReview=()=>{cleared++};
let settingsOpener=nodes.get('settings-open');
let settingsReturnToChat=false;
function showSettings(opener, focus) {"""
        + code
        + """
const layout={focus(){globalThis.focused='layout-open'}};
showSettings(layout, nodes.get('settings-close'));
assert.equal(shell.chat,false);
assert.equal(settingsPanel.hidden,false);
hideSettings();
assert.equal(shell.chat,true);
assert.equal(settingsPanel.hidden,true);
assert.equal(globalThis.focused,'layout-open');
assert.equal(nodes.get('settings-open').attrs['aria-expanded'],'false');
assert.equal(cleared,1);
"""
    )
    _node(script)


def test_cancel_preserves_held_prop_but_clears_table_and_queue():
    source = (
        Path(__file__).parents[1] / "src/kai/backend/avatar/gestures.js"
    ).read_text(encoding="utf-8")
    cancel = source.split("  function cancel() {", 1)[1].split(
        "\n  // A drink needs", 1
    )[0]
    script = (
        """
const assert = require('node:assert/strict');
const g={name:'drink',def:{},queue:[['wave']],tableWanted:1,
  holding:{removeFromParent(){this.removed=true}},
  prop:{removeFromParent(){this.removed=true}},
  table:{visible:true},tableFade:1};
const held=g.holding, prop=g.prop;
const beginTransition=()=>{};
const dropProp=(now)=>{
  if(g.holding){g.holding.removeFromParent();g.holding=null}
  if(now&&g.table){
    if(g.prop){g.prop.removeFromParent();g.prop=null}
    g.tableWanted=0;g.tableFade=0;g.table.visible=false;
  }
};
function cancel() {"""
        + cancel
        + """
cancel();
assert.equal(g.name,null);assert.equal(g.def,null);
assert.deepEqual(g.queue,[]);
assert.equal(g.holding,held);assert.equal(g.prop,null);
assert.equal(g.table.visible,false);
assert.equal(g.tableWanted,0);
assert.equal(g.tableFade,0);
assert.equal(held.removed,undefined);
assert(prop.removed);
g.holding=null;
g.prop={removeFromParent(){this.removed=true}};
g.table.visible=true;
g.tableWanted=1;
g.tableFade=1;
const unheld=g.prop;
cancel();
assert.equal(g.holding,null);assert.equal(g.prop,null);
assert.equal(g.table.visible,false);
assert(unheld.removed);
"""
    )
    _node(script)
