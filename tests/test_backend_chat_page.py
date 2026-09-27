"""The page you can say something on.

`GET /chat` is the page and `POST /chat` is the API, on one path on purpose:
the diary cookie is allowed the first and cannot reach the second, so "open
Kai" and "speak to Kai" stay two permissions without a second path existing to
keep them apart.

The assertions that matter here are about what the HTML does *not* contain. A
chat page is the easiest way to hand the small credential the most personal
thing in the system, and the only reason it is allowed near this one is that
the shell arrives empty.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import COOKIE_NAME, cookie_value
from kai.brain import Brain
from kai.config import load_config

TOKEN = "test-token-that-is-long-enough"
BROWSER = {"Accept": "text/html,application/xhtml+xml"}
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def secured(adapter, memory, tools, personality, planner, speech, diary):
    config = load_config(
        environ={"KAI_AUTH_TOKEN": TOKEN, "KAI_BRAIN_PROVIDER": "echo"}
    )
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    )
    with TestClient(app, follow_redirects=False) as client:
        yield client


def with_cookie(client: TestClient) -> TestClient:
    client.cookies.set(COOKIE_NAME, cookie_value(TOKEN))
    return client


# -- the page -----------------------------------------------------------------


def test_the_page_is_served(client) -> None:
    response = client.get("/chat", headers=BROWSER)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<textarea" in response.text


def test_the_page_does_not_shadow_the_api(client) -> None:
    """Both live on `/chat`. The verb decides, and neither shadows the other."""
    assert client.get("/chat", headers=BROWSER).status_code == 200
    assert client.post("/chat", json={"prompt": "hello"}).status_code == 200


def test_the_page_says_when_tools_are_off(
    adapter, memory, personality, planner, speech, diary
) -> None:
    """A checkbox that silently does nothing is worse than one that is greyed
    out and says why."""
    from kai.tools import build_manager

    config = load_config(environ={"KAI_BRAIN_PROVIDER": "echo"})
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=build_manager(config.tools),
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    )
    with TestClient(app) as client:
        body = client.get("/chat", headers=BROWSER).text
    assert "disabled" in body
    assert "disabled on this host" in body


# -- what the weaker credential buys ------------------------------------------


def test_the_cookie_opens_the_page(secured) -> None:
    """The point of the whole exercise: a phone can reach this."""
    response = with_cookie(secured).get("/chat", headers=BROWSER)
    assert response.status_code == 200
    assert "<textarea" in response.text


def test_the_cookie_still_cannot_say_anything(secured) -> None:
    """`SAFE_METHODS` does the work. Reaching Kai is not speaking to Kai."""
    response = with_cookie(secured).post("/chat", json={"prompt": "hi"})
    assert response.status_code == 401


def test_the_cookie_may_speak_by_voice(secured) -> None:
    """Voice joined the talking allowlist (`COOKIE_POSTS`). The browser reaches
    the microphone only over HTTPS and only with the cookie, so a 401 here would
    put voice behind the token the page deliberately does not carry. An empty
    post is 422, not 401 - it passed auth and failed validation, which is the
    proof that auth let it through."""
    response = with_cookie(secured).post("/chat/voice")
    assert response.status_code != 401, response.status_code
    assert response.status_code == 422


def test_the_cookie_may_hear_kai_speak(secured) -> None:
    """`/speech/say` joined the same allowlist, so the signed-in page can play
    her voice. Same proof as above: an empty body is 422, past auth."""
    response = with_cookie(secured).post("/speech/say", json={})
    assert response.status_code != 401, response.status_code
    assert response.status_code == 422


def test_the_cookie_still_cannot_transcribe_alone(secured) -> None:
    """Only `/speech/say` was added; the rest of `/speech` stays token-only."""
    response = with_cookie(secured).post("/speech/transcribe")
    assert response.status_code == 401


def test_the_page_carries_no_conversation(secured) -> None:
    """The whole argument for letting the cookie near a chat page.

    A transcript rendered into this HTML would hand the deliberately small
    credential the most personal thing here, and the case for scoping it would
    be gone. So a real exchange is recorded first, and then the page is asked
    for with only the cookie.
    """
    started = secured.post("/memory/conversations", json={}, headers=AUTH)
    assert started.status_code in (200, 201), started.text
    conversation = started.json()["id"]

    said = "pomegranate seventeen albatross"
    answered = secured.post(
        "/chat", json={"prompt": said, "conversation_id": conversation}, headers=AUTH
    )
    assert answered.status_code == 200

    # It really is in memory, so the next assertion is about rendering rather
    # than about an exchange that was never stored.
    turns = secured.get(f"/memory/conversations/{conversation}/turns", headers=AUTH)
    assert said in turns.text

    body = with_cookie(secured).get("/chat", headers=BROWSER).text
    assert said not in body
    assert answered.json()["text"] not in body


# -- the script the page cannot work without ---------------------------------


def test_the_script_keeps_its_javascript_escapes() -> None:
    """`SCRIPT` is JavaScript held in a Python string, and Python eats escapes.

    This is the regression test for a bug that reached a browser: `SCRIPT` was
    an ordinary triple-quoted string, so `'\\n\\n'` written for JavaScript
    became a *real newline* inside a JavaScript string literal. That is a
    SyntaxError, and a SyntaxError in this file kills the entire script — every
    handler on the page, not just the line that caused it. The symptom is a
    chat form that reloads the page instead of sending, which looks like a
    server problem and is not one.

    The fix is `SCRIPT = r\"\"\"`, and this asserts the escapes survive rather
    than asserting the `r` is present, because what matters is the output.
    """
    from kai.backend.chat_page import SCRIPT

    assert "\\n" in SCRIPT, "the newline escape was eaten; is SCRIPT still raw?"
    assert "\\u00b7" in SCRIPT, "the unicode escape was eaten"

    # No JavaScript string literal may span a line. Checked on the statements
    # that carry escapes, which is where this went wrong.
    for line in SCRIPT.splitlines():
        if "indexOf(" in line or ".split(" in line:
            assert line.count("'") % 2 == 0, f"unterminated literal: {line!r}"


def test_one_transport_now_that_the_stream_runs_tools() -> None:
    """This test used to assert the opposite, and was right to.

    `/chat/stream` had no tool support, so streaming a turn that asked for
    tools would have answered as though they were never asked for - and the
    tick box had to pick the transport instead. The stream runs the agent loop
    now, reports each tool as it finishes and carries a pending write on its
    `done` frame, so there is one door again.
    """
    from kai.backend.chat_page import SCRIPT

    assert "'/chat/stream'" in SCRIPT
    assert "use_tools: document.getElementById('tools').checked" in SCRIPT
    # The old fork, gone rather than left behind as a second path that can rot.
    assert "wantsTools" not in SCRIPT
    assert "await call('/chat'," not in SCRIPT


def test_a_tool_is_reported_while_it_happens() -> None:
    """The felt problem: a turn that uses tools spends most of its time before
    the first token, and a blank box for that stretch is why ticking the box
    felt like turning streaming off."""
    from kai.backend.chat_page import SCRIPT

    assert "name === 'tool'" in SCRIPT
    assert "'ran '" in SCRIPT


def test_a_drafted_plan_is_rendered() -> None:
    """`propose_plan` is a READ tool: it runs without asking and returns no
    prose, so `text` is empty and the plan arrives in `proposed_plan`. The page
    read only `text` and showed "(nothing)" while the plan sat there unread -
    found by asking Kai to plan something on the live page."""
    from kai.backend.chat_page import SCRIPT

    assert "if (data.proposed_plan) drew(" in SCRIPT
    assert "function drew(" in SCRIPT
    # The empty-answer fallback has to know about it too, or the bubble still
    # reads "(nothing)" directly above a rendered plan.
    assert "data.proposed_plan ? 'Here is what I would do.'" in SCRIPT


# -- a credential in the message box ------------------------------------------


def credential_pattern():
    """The page's own regex, compiled by Python.

    The pattern is compatible between the two languages, so this tests the
    literal that ships rather than a copy of it that can drift.
    """
    import re

    from kai.backend.chat_page import SCRIPT

    found = re.search(r"const CREDENTIAL = /(.+)/;", SCRIPT)
    assert found, "the guard's pattern is gone"
    return re.compile(found.group(1))


def test_a_bare_token_is_caught() -> None:
    """The exact shape that was pasted into the message box on 2026-09-08."""
    import secrets

    pattern = credential_pattern()
    for _ in range(5):
        assert pattern.match(secrets.token_urlsafe(32))


def test_the_whole_env_line_is_caught_too() -> None:
    """`grep KAI_AUTH_TOKEN ~/kai/app/.env` prints the whole line, and the
    obvious copy takes the prefix with it."""
    import secrets

    pattern = credential_pattern()
    # A real value, not forty a's - which the guard now correctly ignores,
    # because a run of one letter is not what a token looks like.
    assert pattern.match("KAI_AUTH_TOKEN=" + secrets.token_urlsafe(32))


def test_ordinary_messages_are_not_caught() -> None:
    """A guard that fires on real messages is one people learn to click past."""
    pattern = credential_pattern()
    for message in (
        "hi",
        "What did you write in your diary on the 6th?",
        "Write a file called notes.md containing three bullet points about tea.",
        # Thirty-four letters. This tripped the first version of the guard,
        # which is what the `(?![A-Za-z]+$)` in the pattern is for.
        "supercalifragilisticexpialidocious",
        "Supercalifragilisticexpialidocious",
        "read_file",
        "",
    ):
        assert not pattern.match(message), message


def test_a_commit_sha_is_caught_and_that_is_why_it_asks() -> None:
    """The known false positive, asserted rather than hidden.

    A 40-character hex string is indistinguishable from a token by shape, and
    asking about one is an ordinary thing to do in this repository. It is the
    reason the guard offers "Send it anyway" instead of refusing.
    """
    assert credential_pattern().match("3583742a1b2c3d4e5f60718293a4b5c6d7e8f901")


def test_the_guard_runs_before_anything_is_sent() -> None:
    """Nothing may reach the network, because what reaches the network is
    stored for good - which is the whole problem."""
    from kai.backend.chat_page import SCRIPT

    assert "if (caught(text)) return;" in SCRIPT
    assert SCRIPT.index("if (caught(text)) return;") < SCRIPT.index("    send(text);")


def test_it_offers_the_box_the_value_was_meant_for() -> None:
    """The mistake is "wrong field", so the fix on offer is the right field."""
    from kai.backend.chat_page import SCRIPT

    assert "Use it as my token" in SCRIPT
    assert "Send it anyway" in SCRIPT
