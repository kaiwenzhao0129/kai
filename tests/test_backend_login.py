"""The cookie that lets a phone read the diary.

The property under test throughout is that the cookie is a *smaller*
credential than the token, not an equal one: it opens the page and nothing
else. Everything here runs against a backend with a token configured, because
that is the only deployment in which any of it exists.
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import COOKIE_NAME, cookie_value
from kai.brain import Brain
from kai.config import load_config
from kai.diary import Source

TOKEN = "test-token-that-is-long-enough"
BROWSER = {"Accept": "text/html,application/xhtml+xml"}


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
    # follow_redirects off: which redirect happens is most of what is asserted.
    with TestClient(app, follow_redirects=False) as client:
        yield client


@pytest.fixture
def an_entry(diary):
    diary.write(
        date(2026, 8, 4),
        sources=lambda start, end: [
            Source(at=start, kind="turn", who="user", text="hello")
        ],
        writer=lambda system, prompt: "TITLE: A day\n\nSomething happened.",
        voice="You are Kai.",
        model="fake-model",
    )
    return date(2026, 8, 4)


def sign_in(client, token: str = TOKEN):
    """Post the form. The client keeps whatever cookie comes back, as a
    browser would - so nothing after this needs to pass one by hand."""
    return client.post("/login", data={"token": token})


def test_followup_cookie_controls_do_not_open_memory_mutation(secured) -> None:
    sign_in(secured)
    assert secured.get("/followups").status_code == 200
    assert secured.put("/followups/settings", json={"enabled": True}).status_code == 200
    assert secured.post("/followups/claim").status_code == 200
    assert secured.get("/memory/export").status_code == 401
    assert (
        secured.put("/memory/1", json={"content": "some correction"}).status_code == 401
    )
    assert secured.post("/runs/1/approve", json={}).status_code == 401


def holding(client, value: str):
    """A client already carrying a cookie, without having signed in for it."""
    client.cookies.set(COOKIE_NAME, value)
    return client


# -- getting in ---------------------------------------------------------------


def test_a_browser_without_a_cookie_is_sent_to_the_login_form(secured) -> None:
    """Not a JSON 401, which a browser would render as text."""
    response = secured.get("/diary", headers=BROWSER)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_the_login_form_is_reachable_without_credentials(secured) -> None:
    response = secured.get("/login", headers=BROWSER)
    assert response.status_code == 200
    assert 'type="password"' in response.text
    assert 'action="/login"' in response.text
    assert '<body class="screen">' in response.text
    assert 'class="page screen-page"' in response.text


def test_the_right_token_sets_a_cookie_and_opens_the_kai_home(
    secured, an_entry
) -> None:
    response = sign_in(secured)
    assert response.status_code == 303
    assert response.headers["location"] == "/"

    assert response.cookies[COOKIE_NAME] == cookie_value(TOKEN)

    home = secured.get("/", headers=BROWSER)
    assert home.status_code == 200
    assert "Character only" in home.text

    page = secured.get("/diary", headers=BROWSER)
    assert page.status_code == 200
    assert "Something happened." in page.text


def test_the_cookie_opens_the_face_and_its_stream(secured) -> None:
    """A page that authenticates while its data source does not renders once and
    then sits frozen - which is exactly how this was found, with `/companion`
    returning a JSON 401 in a browser on the morning of a test run.

    The stream is in `COOKIE_PATHS` for the same reason the page is: a face with
    no bus is a picture.
    """
    sign_in(secured)

    assert secured.get("/companion", headers=BROWSER).status_code == 200
    assert secured.get("/device/view", headers=BROWSER).status_code == 200


def test_the_cookie_can_watch_the_mood_and_cannot_set_it(secured) -> None:
    """The bound that makes the widening defensible.

    Reading the bus is an activity, an emotion, a gaze and a revision - strictly
    less than the console already shows. Writing it stays token-only, because
    `SAFE_METHODS` is GET and HEAD.
    """
    sign_in(secured)

    assert secured.post("/device", json={"emotion": "happy"}).status_code == 401


def test_the_cookie_is_not_the_token(secured) -> None:
    """A cookie jar that leaks must not yield a Bearer credential."""
    cookie = sign_in(secured).cookies[COOKIE_NAME]
    assert TOKEN not in cookie
    replayed = {"Authorization": f"Bearer {cookie}"}
    assert (
        secured.post("/chat", json={"prompt": "hi"}, headers=replayed).status_code
        == 401
    )


def test_the_cookie_is_hardened(secured) -> None:
    header = sign_in(secured).headers["set-cookie"].lower()
    assert "httponly" in header
    assert "samesite=strict" in header
    assert "path=/" in header
    # Not Secure over plain HTTP: the transport here is a WireGuard tunnel, and
    # a Secure cookie would simply never be sent.
    assert "secure" not in header


def test_the_wrong_token_does_not(secured) -> None:
    response = sign_in(secured, "wrong-token-but-long-enough")
    assert response.status_code == 303
    assert response.headers["location"] == "/login?failed=1"
    assert COOKIE_NAME not in response.cookies
    assert "not right" in secured.get("/login?failed=1", headers=BROWSER).text


# -- the scope of the cookie --------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("post", "/chat", {"prompt": "hi"}),
        ("get", "/tools", None),
        ("post", "/memory/search", {"query": "x"}),
        ("get", "/memory/recall", None),
        ("get", "/diary/entries", None),
        ("get", "/diary/entries/2026-08-04", None),
        ("post", "/diary/entries", {}),
    ],
)
def test_the_cookie_opens_the_page_and_nothing_else(
    secured, method, path, payload
) -> None:
    """A stolen cookie reads pages. It cannot run a tool, search memory or
    write a day.

    `/status` left this list on 2026-09-17 when the unified surface at `/` began
    showing the same counts the console already showed it. What stayed is the
    shape that matters: the cookie reaches the endpoints a person needs to look
    and to talk, and nothing that acts.
    """
    client = holding(secured, cookie_value(TOKEN))
    call = getattr(client, method)
    response = call(path) if payload is None else call(path, json=payload)
    assert response.status_code == 401, f"{method} {path} accepted the cookie"


def test_the_cookie_can_talk_and_be_remembered(secured) -> None:
    """The one-sign-in widening, stated as a test.

    A signed-in page must be able to say something and have it recorded, or the
    day leaves no turns behind and the growth ladder has no input at all
    (`specs/phase-5.md` step 4). Before this, the page's answer was a second box
    asking for the token - the arrangement that caused #107.
    """
    client = holding(secured, cookie_value(TOKEN))

    assert client.get("/", headers=BROWSER).status_code == 200
    assert client.get("/status").status_code == 200

    made = client.post("/memory/conversations", json={})
    assert made.status_code in (200, 201)
    assert (
        client.get(f"/memory/conversations/{made.json()['id']}/turns").status_code
        == 200
    )

    said = client.post(
        "/chat/stream",
        json={"prompt": "hello", "conversation_id": made.json()["id"]},
    )
    assert said.status_code == 200


def test_talking_is_not_acting(secured) -> None:
    """The bound that makes the widening defensible: the cookie can hold a
    conversation and cannot approve anything or write anywhere else."""
    client = holding(secured, cookie_value(TOKEN))

    assert client.post("/runs/1/approve", json={}).status_code == 401
    assert client.post("/memory/store", json={"content": "x"}).status_code == 401
    assert client.post("/device", json={"emotion": "happy"}).status_code == 401


def test_console_reads_and_touch_controls_do_not_unlock_mutations(secured):
    client = holding(secured, cookie_value(TOKEN))
    for path in ("/console", "/memory/observed", "/memory/candidates"):
        assert client.get(path).status_code == 200
    for motion in ("feed", "hug", "drink"):
        assert client.put("/device/motion", json={"motion": motion}).status_code == 200
    for path in ("/runs/1/approve", "/memory/1/confirm", "/personality/traits/promote"):
        assert client.post(path, json={}).status_code == 401
    assert client.delete("/memory/1").status_code == 401
    assert client.post("/memory/conversations/1/turns", json={}).status_code == 401


def test_the_cookie_cannot_delete_a_day(secured, an_entry) -> None:
    """A safe-method restriction, not merely a path one."""
    client = holding(secured, cookie_value(TOKEN))
    assert client.delete(f"/diary/entries/{an_entry.isoformat()}").status_code == 401


def test_a_forged_cookie_is_rejected(secured) -> None:
    for forged in (TOKEN, "0" * 64, cookie_value("another-token-entirely")):
        response = holding(secured, forged).get("/diary", headers=BROWSER)
        assert response.status_code == 303  # bounced to the form


def test_the_header_still_opens_everything(secured, an_entry) -> None:
    """The cookie is an addition, not a replacement."""
    auth = {"Authorization": f"Bearer {TOKEN}"}
    assert secured.get("/diary", headers=auth).status_code == 200
    assert secured.get("/diary/entries", headers=auth).status_code == 200
    assert secured.post("/chat", json={"prompt": "hi"}, headers=auth).status_code == 200


# -- getting out --------------------------------------------------------------


def test_signing_out_clears_the_cookie(secured) -> None:
    response = holding(secured, cookie_value(TOKEN)).post("/logout")
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert (
        'kai_diary=""' in response.headers["set-cookie"]
        or "Max-Age=0" in (response.headers["set-cookie"])
    )


def test_the_page_offers_a_way_out_when_a_cookie_got_you_in(secured, an_entry) -> None:
    page = holding(secured, cookie_value(TOKEN)).get("/diary", headers=BROWSER)
    assert 'action="/logout"' in page.text


def test_the_page_offers_no_way_out_to_a_header_caller(secured, an_entry) -> None:
    """There is nothing a button could revoke; they hold the token itself."""
    page = secured.get("/diary", headers={"Authorization": f"Bearer {TOKEN}"})
    assert "/logout" not in page.text


# -- the open deployment ------------------------------------------------------


def test_without_a_token_the_login_form_just_steps_aside(client) -> None:
    """A loopback backend has no secret to ask for, and a box that accepts
    anything would be theatre."""
    response = client.get("/login", headers=BROWSER, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


def test_without_a_token_the_diary_is_simply_open(client) -> None:
    assert client.get("/diary").status_code == 200
