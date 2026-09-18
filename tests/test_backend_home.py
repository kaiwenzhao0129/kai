"""The unified surface at `/`.

Three links was three applications (`specs/phase-5.md` §22). What can be tested
about a page is not whether it looks right but whether it is one system: that it
composes the existing face rather than growing a second one, that it talks to the
endpoints a signed-in person can actually reach, and that it no longer asks for a
credential beside the message box.
"""

from __future__ import annotations

from kai.backend._face import FACE_JS, FACE_SVG
from kai.backend.companion_page import PAGE as COMPANION
from kai.backend.device import EMOTIONS
from kai.backend.home_page import PAGE, render


def test_the_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_there_is_one_face_not_two():
    """Both surfaces embed the same constants.

    A second copy would drift, and a companion whose two renderings disagree is
    the box of parts `device.py` exists to prevent.
    """
    assert FACE_SVG in PAGE
    assert FACE_SVG in COMPANION
    assert FACE_JS in PAGE


def test_every_mood_lights_the_room():
    """The page is tinted by what Kai feels, so every feeling needs a colour.

    Add a ninth emotion without one and the room would silently stay the colour
    of the last mood, which reads as the page having frozen.
    """
    missing = [e for e in sorted(EMOTIONS) if f"  {e}:" not in PAGE]
    assert not missing, f"no mood colour for: {missing}"


def test_it_asks_for_no_token():
    """The box removed here is the one that caused #107 - a credential pasted
    into the message field, stored as a turn, recalled into a prompt, rotated.

    One sign-in covers it now, which is only true because `auth.py` lets the
    cookie reach the two endpoints below and nothing else.
    """
    assert "/chat/stream" in PAGE
    assert "/memory/conversations" in PAGE
    assert 'type="password"' not in PAGE
    assert "Authorization" not in PAGE


def test_it_records_what_was_said():
    """A conversation is created before anything is sent. Without it the turns
    are never stored and the growth ladder has no input at all."""
    assert "conversationId" in PAGE
    assert "conversation_id" in PAGE


def test_render_returns_the_page():
    assert render() is PAGE
