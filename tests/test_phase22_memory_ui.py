"""Exercise the Settings memory controls in a local browser fixture."""

import re

import pytest

from kai.backend.home_page import _JS, PAGE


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
              window.confirm = () => true;
              window.fetch = async (path, options = {}) => {
                window.calls.push({path, options});
                if (path === '/memory/export')
                  return {ok:true,status:200,json:async () =>
                    ({memories:window.records})};
                if (options.method === 'POST' && path.endsWith('/confirm')) {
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
              document.getElementById('settings-panel').hidden = false;
              document.getElementById('settings-voice').hidden = true;
              document.getElementById('settings-room').hidden = false;
            }""")
            page.locator("#memory-review").evaluate("el => {el.open = true}")
            page.locator("#memory-token").fill("test-secret")
            page.locator("#memory-load").click()
            page.locator(".memory-item").wait_for()
            assert "green tea" in page.locator(".memory-item").inner_text()
            page.get_by_role("button", name="Confirm memory 7").click()
            page.get_by_text("Memory confirmed across devices.").wait_for()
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
