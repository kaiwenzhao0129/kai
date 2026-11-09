"""Exercise the Settings memory controls in a local browser fixture."""

import json
import re

import pytest

from kai.backend.home_page import _JS, PAGE


@pytest.mark.parametrize(
    "width,height", [(800, 1280), (1280, 800), (1024, 600), (360, 640)]
)
def test_memory_learning_controls_have_touch_targets(width, height):
    playwright = pytest.importorskip("playwright.sync_api")
    html = re.sub(r"<script\b.*?</script>", "", PAGE, flags=re.I | re.S)
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(
                viewport={"width": width, "height": height}, has_touch=True
            )
            page.set_content(html)
            page.locator("#settings-panel").evaluate("el => {el.hidden = false}")
            page.locator("#settings-voice").evaluate("el => {el.hidden = true}")
            page.locator("#settings-room").evaluate("el => {el.hidden = false}")
            page.locator("#memory-review").evaluate("el => {el.open = true}")
            for selector in (
                "#memory-learning-save",
                "#memory-pause",
                "#memory-learning",
            ):
                target = (
                    page.locator(selector)
                    if selector == "#memory-learning-save"
                    else page.locator(selector).locator("xpath=parent::label")
                )
                box = target.bounding_box()
                assert box is not None and box["height"] >= 44, selector
                if selector == "#memory-learning-save":
                    assert box["width"] >= 44
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            browser.close()


def test_review_correct_forget_and_clear_token_in_browser():
    playwright = pytest.importorskip("playwright.sync_api")
    html = re.sub(r"<script\b.*?</script>", "", PAGE, flags=re.I | re.S)
    script = (
        "function savedSource(source) {"
        + _JS.split("function savedSource(source) {", 1)[1].split(
            "// The task clock", 1
        )[0]
    )

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 800, "height": 1280})
        try:
            page.set_content(html)
            page.evaluate("""() => {
              window.records = [{id:7,kind:'fact',origin:'inferred',
                content:'The user may like green tea.',source:'conversation:9',
                sources:['conversation:9'],created_at:'2026-10-20T10:00:00Z',
                evidence:1}];
              window.calls = [];
              window.learning = true;
                  window.learningConfigured = true;
              window.failConfirm = true;
              window.selectSettingsTab = () => {};
              window.showSettings = () => {};
              window.confirm = () => true;
              window.fetch = async (path, options = {}) => {
                window.calls.push({path, options});
                if (path === '/memory/export')
                  return {ok:true,status:200,json:async () =>
                    ({memories:window.records})};
                if (path === '/memory/learning' && options.method === 'PUT') {
                  window.learning = JSON.parse(options.body).enabled;
                  return {ok:true,status:200,json:async () =>
                    ({enabled:window.learning,
                      configured:window.learningConfigured})};
                }
                if (path === '/memory/learning')
                  return {ok:true,status:200,json:async () =>
                    ({enabled:window.learning,
                      configured:window.learningConfigured})};
                if (options.method === 'POST' && path.endsWith('/confirm')) {
                  if (window.failConfirm)
                    return {ok:false,status:503};
                  window.records[0] = {...window.records[0],
                    origin:'explicit',confirmed_at:'2026-10-21T10:00:00Z'};
                  return {ok:true,status:200};
                }
                if (options.method === 'PUT') {
                  window.records[0] = {...window.records[0],
                    content:JSON.parse(options.body).content,
                    origin:'explicit correction'};
                  return {ok:true,status:200};
                }
                if (options.method === 'DELETE') {
                  window.records = [];
                  return {ok:true,status:204};
                }
                throw Error('unexpected request');
              };
            }""")
            page.add_script_tag(content=script)
            page.evaluate("""() => {
              const answer = document.createElement('article');
              answer.id = 'synthetic-answer';
              document.body.appendChild(answer);
              showMemoryContext(answer, [window.records[0]]);
            }""")
            page.get_by_role(
                "button", name="Review tentative memory in Settings"
            ).click()
            assert page.evaluate("window.calls.length") == 0
            assert not page.evaluate("mutedMemoryPrompts.has(7)")
            assert page.locator("#synthetic-answer .memory-checkin").count() == 1
            page.evaluate("""() => {
              document.getElementById('settings-panel').hidden = false;
              document.getElementById('settings-voice').hidden = true;
              document.getElementById('settings-room').hidden = false;
            }""")
            page.locator("#memory-review").evaluate("el => {el.open = true}")
            page.locator("#memory-token").fill("test-secret")
            page.locator("#memory-load").click()
            page.locator(".memory-item").wait_for()
            assert not page.locator("#memory-learning").is_checked()
            assert page.locator("#memory-learning-state").inner_text() == (
                "Automatic learning is active across devices."
            )
            page.locator("#memory-learning").check()
            page.locator("#memory-learning-save").click()
            assert page.locator("#memory-learning-state").inner_text() == (
                "Automatic learning is paused across devices."
            )
            page.get_by_text(
                "Learning preference saved. Existing memory is unchanged."
            ).wait_for()
            assert page.evaluate("window.learning") is False
            assert "green tea" in page.locator(".memory-item").inner_text()
            assert "green tea" in page.locator(".memory-item").inner_text()
            page.get_by_role("button", name="Confirm memory 7").click()
            page.get_by_text("Memory service unavailable (503).").wait_for()
            assert page.locator("#synthetic-answer .memory-checkin").count() == 1
            assert not page.evaluate("mutedMemoryPrompts.has(7)")
            page.evaluate("window.failConfirm = false")
            page.get_by_role("button", name="Confirm memory 7").click()
            page.get_by_text("Memory confirmed across devices.").wait_for()
            assert page.locator("#synthetic-answer .memory-checkin").count() == 0
            assert page.evaluate("mutedMemoryPrompts.has(7)")
            assert page.get_by_role("button", name="Confirm memory 7").count() == 0
            page.get_by_role("button", name="Correct memory 7").click()
            page.locator(".memory-edit").fill("The user prefers oolong tea.")
            page.get_by_role("button", name="Save correction").click()
            page.get_by_text("Correction saved across devices.").wait_for()
            assert "oolong tea" in page.locator(".memory-item").inner_text()
            page.get_by_role("button", name="Forget memory 7").click()
            page.get_by_text("Memory forgotten across devices.").wait_for()
            assert page.locator(".memory-item").count() == 0
            assert page.evaluate(
                "window.calls.every(call => "
                "call.options.headers.Authorization === 'Bearer test-secret')"
            )
            page.locator("#memory-review").evaluate("el => {el.open = false}")
            page.wait_for_function(
                "document.getElementById('memory-token').value === ''"
            )
        finally:
            browser.close()


def test_tentative_chat_context_opens_the_matching_private_review_without_writing():
    playwright = pytest.importorskip("playwright.sync_api")
    html = re.sub(r"<script\b.*?</script>", "", PAGE, flags=re.I | re.S)
    script = _JS.split("const mutedMemoryPrompts = new Set();", 1)[1].split(
        "const memoryReview =", 1
    )[0]

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 800, "height": 1280})
        try:
            page.set_content(html)
            page.evaluate("""() => {
              window.reviewed = null;
              window.selectedTab = null;
              window.settingsShown = false;
              window.tokenFocused = false;
              window.memoryWrites = 0;
              window.fetch = (...args) => {
                window.memoryWrites++;
                return Promise.reject(new Error('unexpected memory request'));
              };
              window.memoryReview = document.getElementById('memory-review');
              window.memoryStatus = document.getElementById('memory-status');
              window.memoryToken = document.getElementById('memory-token');
              window.memoryToken.addEventListener('focus', () => {
                window.tokenFocused = true;
              });
              window.selectSettingsTab = index => { window.selectedTab = index; };
              window.showSettings = () => {
                window.settingsShown = true;
                document.getElementById('settings-panel').hidden = false;
                    document.getElementById('settings-voice').hidden = true;
                    document.getElementById('settings-room').hidden = false;
              };
            }""")
            # Bind lexical names used by the production handler to observable
            # fixture state; no request or memory mutation is made here.
            harness = (
                """
let pendingMemoryReviewId = null;
const mutedMemoryPrompts = new Set();
function savedSource() { return 'Saved source'; }
const memoryReview = window.memoryReview;
const memoryStatus = window.memoryStatus;
const memoryToken = window.memoryToken;
const selectSettingsTab = window.selectSettingsTab;
const showSettings = window.showSettings;
"""
                + script
                + """
window.showMemoryContext = showMemoryContext;
window.pendingMemoryId = () => pendingMemoryReviewId;
"""
            )
            page.add_script_tag(content=harness)
            page.evaluate("""() => {
              const answer = document.createElement('div');
              showMemoryContext(answer, [
                {id:17,kind:'preference',origin:'inferred',content:'Tentative',
                  source:'conversation:3'},
                {id:18,kind:'preference',origin:'explicit',content:'Confirmed',
                  confirmed_at:'2026-10-20T10:00:00Z'}
              ]);
              document.body.append(answer);
            }""")
            button = page.get_by_role(
                "button", name="Review tentative memory in Settings"
            )
            assert button.count() == 1
            checkin = page.locator(".memory-checkin")
            assert "tentative note" in checkin.inner_text()
            assert "Tentative" not in checkin.inner_text()
            button.click()
            assert page.evaluate("window.pendingMemoryId()") == 17
            assert page.evaluate("window.selectedTab") == 2
            assert page.evaluate("window.settingsShown") is True
            assert page.locator("#memory-review").evaluate("el => el.open") is True
            assert page.evaluate("window.tokenFocused") is True
            assert page.evaluate("window.memoryWrites") == 0
            assert (
                "Enter the admin token" in page.locator("#memory-status").inner_text()
            )
            assert page.locator("#memory-token").input_value() == ""
        finally:
            browser.close()


def test_confirmed_note_checkin_requires_time_and_wording_review():
    playwright = pytest.importorskip("playwright.sync_api")
    html = re.sub(r"<script\b.*?</script>", "", PAGE, flags=re.I | re.S)
    render = (
        "function renderMemoryReview(records) {"
        + _JS.split("function renderMemoryReview(records) {", 1)[1].split(
            "async function loadMemoryReview", 1
        )[0]
    )
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 800, "height": 1280})
        try:
            page.set_content(html)
            page.evaluate("""() => {
              document.getElementById('settings-panel').hidden = false;
              document.getElementById('settings-voice').hidden = true;
              document.getElementById('settings-room').hidden = false;
              document.getElementById('memory-review').open = true;
            }""")
            page.add_script_tag(
                content=(
                    """
const memoryList = document.getElementById('memory-list');
const memoryStatus = document.getElementById('memory-status');
let writes = [];
let refreshed = 0;
function savedSource() { return 'Saved source'; }
async function memoryRequest(path, options) {
  writes.push({path, options});
  return {ok:true, json:async () => ({id:3})};
}
function refreshFollowups() { refreshed++; }
"""
                    + render
                    + "\nwindow.renderCheckin = renderMemoryReview;"
                    + "\nwindow.checkinWrites = () => writes;"
                    + "\nwindow.checkinRefreshes = () => refreshed;"
                )
            )
            page.evaluate("""() => renderCheckin([{
              id:7,kind:'preference',origin:'explicit',confirmed_at:'2026-11-02',
              content:'The test person likes a fictional Friday routine.',
              source:'conversation:3',created_at:'2026-11-01',sources:[]
            }])""")
            plan = page.get_by_role("button", name="Plan check-in from memory 7")
            assert plan.count() == 1
            assert page.evaluate("checkinWrites().length") == 0
            plan.click()
            assert page.get_by_label("Topic", exact=True).input_value()
            assert page.get_by_label("Check-in time").input_value()
            page.get_by_label("What Kai will say").fill(
                "Ready for the fictional routine?"
            )
            assert page.evaluate("checkinWrites().length") == 0
            page.get_by_role("button", name="Schedule check-in").click()
            page.get_by_text("Check-in scheduled.", exact=False).wait_for()
            writes = page.evaluate("checkinWrites()")
            assert len(writes) == 1
            assert writes[0]["path"] == "/followups"
            payload = json.loads(writes[0]["options"]["body"])
            assert payload["memory_id"] == 7
            assert payload["opener"] == "Ready for the fictional routine?"
            assert page.evaluate("checkinRefreshes()") == 1
        finally:
            browser.close()
