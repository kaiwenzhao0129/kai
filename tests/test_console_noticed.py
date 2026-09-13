"""What Kai has noticed, on the page where waiting things live.

The confirmation gate was built and nothing announced it. An inferred
preference sat inert and invisible — which is a worse failure than the one the
gate prevents, because silently doing nothing looks identical to having nothing
to do.

The assertion that matters most is about the credential. `auth.py` lets the
diary cookie render `/console` only while what it shows is *"status and pending
actions, never memories"*, and a preference **is** a memory. So the count is
server-rendered and the sentences are not.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import COOKIE_NAME, cookie_value
from kai.backend.console_page import _noticed
from kai.brain import Brain
from kai.config import load_config
from kai.memory import Kind

TOKEN = "test-token-that-is-long-enough"
BROWSER = {"Accept": "text/html,application/xhtml+xml"}
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SECRET = "Prefers being addressed as Captain at all times"


@pytest.fixture
def secured(adapter, memory, tools, personality, planner, speech, diary):
    memory.store(SECRET, kind=Kind.PREFERENCE, inferred=True, source="conversation:7")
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


# -- the credential boundary ---------------------------------------------------


def test_the_cookie_sees_the_count_and_not_the_sentence(secured) -> None:
    """The whole reason this is a count.

    `/console` is renderable with a credential that must never reach memory
    content. "One thing is waiting" is status; what that thing says is not.
    """
    secured.cookies.set(COOKIE_NAME, cookie_value(TOKEN))
    body = secured.get("/console", headers=BROWSER).text

    assert "Kai has noticed 1 thing" in body
    assert SECRET not in body


def test_the_token_sees_it_through_the_endpoint(secured) -> None:
    """Which is where the page fetches it from, with the token the person
    pastes - not from the server-rendered HTML."""
    rows = secured.get("/memory/observed?kind=preference", headers=AUTH).json()

    assert [r["content"] for r in rows] == [SECRET]


def test_the_cookie_cannot_reach_that_endpoint(secured) -> None:
    secured.cookies.set(COOKIE_NAME, cookie_value(TOKEN))
    assert secured.get("/memory/observed").status_code == 401


# -- what the page says --------------------------------------------------------


def test_nothing_noticed_says_so_plainly() -> None:
    rendered = _noticed(0)
    assert "has not worked anything out" in rendered
    assert "Show me" not in rendered


def test_it_says_the_things_are_not_acting_yet() -> None:
    """Otherwise the section reads as a list of rules Kai is already following,
    which is the opposite of true and the opposite of reassuring."""
    rendered = _noticed(3)

    assert "Kai has noticed 3 things" in rendered
    assert "Nothing here is shaping replies" in rendered


def test_one_thing_is_not_one_things() -> None:
    assert "1 thing " in _noticed(1)
    assert "1 things" not in _noticed(1)


def test_agreeing_is_one_at_a_time(secured) -> None:
    """No "agree to all". Agreeing to eleven things at once is not agreeing to
    eleven things - the same rule `POST /memory/{id}/confirm` follows."""
    from kai.backend.console_page import SCRIPT

    assert "/confirm" in SCRIPT
    assert "agree-all" not in SCRIPT
    assert "confirmAll" not in SCRIPT


def test_forgetting_is_offered_next_to_agreeing(secured) -> None:
    """A person shown something Kai inferred needs both answers on the page.
    Offering only "agree" makes the quiet option "leave it there forever"."""
    from kai.backend.console_page import SCRIPT

    assert "'Forget it'" in SCRIPT
    assert "DELETE" in SCRIPT


# -- it reflects reality -------------------------------------------------------


def test_confirming_removes_it_from_what_is_noticed(secured) -> None:
    rows = secured.get("/memory/observed?kind=preference", headers=AUTH).json()
    secured.post(f"/memory/{rows[0]['id']}/confirm", headers=AUTH)

    assert secured.get("/memory/observed", headers=AUTH).json() == []
    secured.cookies.set(COOKIE_NAME, cookie_value(TOKEN))
    assert (
        "has not worked anything out" in secured.get("/console", headers=BROWSER).text
    )


def test_a_preference_you_stated_never_appears_here(
    adapter, memory, tools, personality, planner, speech, diary
) -> None:
    """Confirmation is for what Kai inferred. Asking somebody to agree to their
    own sentence is ceremony, not consent."""
    memory.store("Prefers metric units", kind=Kind.PREFERENCE)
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
    with TestClient(app) as client:
        body = client.get("/console", headers={**BROWSER, **AUTH}).text

    assert "has not worked anything out" in body
