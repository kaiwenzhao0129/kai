"""The unified surface at `/`.

Three links was three applications (`specs/phase-5.md` §22). What can be tested
about a page is not whether it looks right but whether it is one system: that it
composes the existing face rather than growing a second one, that it talks to the
endpoints a signed-in person can actually reach, and that it no longer asks for a
credential beside the message box.
"""

from __future__ import annotations

from kai.backend.device import EMOTIONS
from kai.backend.home_page import PAGE, render


def test_the_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_the_face_is_the_3d_avatar():
    """The face on `/` is the 3D avatar served from /avatar, booted as an ES
    module. There is deliberately no 2D face here anymore - the /companion page
    keeps the 2D face; this surface is the character on the left, chat on the
    right. A regressed import map or module path would silently blank the face.
    """
    assert 'type="importmap"' in PAGE
    assert "/avatar/kai-avatar.js" in PAGE
    assert 'id="avatar3d"' in PAGE
    # The 2D face is gone from this surface on purpose.
    assert 'id="face2d"' not in PAGE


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

    One sign-in covers chat. Phase 22's separate Settings memory review uses
    a bearer token for private export and mutation, never the chat form.
    """
    assert "/chat/stream" in PAGE
    assert "/memory/conversations" in PAGE
    chat_form = PAGE.split('<form class="compose" id="compose">', 1)[1].split(
        "</form>", 1
    )[0]
    assert 'type="password"' not in chat_form
    assert "token" not in chat_form.lower()
    assert PAGE.count('type="password"') == 1
    assert 'id="memory-token" type="password"' in PAGE
    assert PAGE.count("Authorization") == 1
    assert 'return {Authorization: `Bearer ${token}`};' in PAGE


def test_it_records_what_was_said():
    """A conversation is created before anything is sent. Without it the turns
    are never stored and the growth ladder has no input at all."""
    assert "conversationId" in PAGE
    assert "conversation_id" in PAGE


def test_render_returns_the_page():
    assert render() is PAGE


# -- the box that went missing -------------------------------------------------


def test_the_front_door_can_ask_for_tools():
    """`/chat` has always had this box. The page that replaced it as the front
    door did not carry it, so every tool in the registry was unreachable from
    the surface people actually use - `read_own_condition` included, whose
    whole purpose is answering "have you noticed anything wrong with
    yourself?".

    A tool that is registered and unreachable is the failure this project keeps
    finding, and this one was introduced by the page meant to make Kai one
    thing rather than three.
    """
    assert 'id="tools"' in PAGE
    assert "use_tools" in PAGE


def test_the_box_starts_unticked_and_off():
    """Unticked because tool schemas cost about 415 tokens on every turn of the
    loop; disabled because whether tools exist at all is the host's decision,
    which `/status` already reports."""
    assert 'type="checkbox" id="tools" disabled' in PAGE
    assert "checked" not in PAGE.split('id="tools"')[1].split(">")[0]
    assert "status.tools_enabled" in PAGE


# -- her voice -----------------------------------------------------------------


def test_she_speaks_through_the_voice_endpoint():
    assert '"/speech/say"' in PAGE


def test_the_voice_box_hides_until_the_host_has_a_voice():
    """Offered only when `/status` says there is a voice, so the box never
    promises speech that would come back 501."""
    assert 'id="speak-row" hidden' in PAGE
    assert "status.voice_available" in PAGE


def test_her_mouth_follows_the_audio():
    """The analyser reads the sound actually playing; the level it measures is
    what opens the mouth. The procedural timer is only the fallback."""
    assert "getFloatTimeDomainData" in PAGE
    assert "updateMouthSync(shape, level)" in PAGE


def test_a_new_message_interrupts_her():
    """Barge-in: Send and the mic tap both stop whatever she is saying."""
    assert PAGE.count("voice.stop()") >= 2


def test_the_page_is_still_a_constant():
    """Nothing about tools is rendered into it. The page says what it needs and
    asks `/status` for the rest, which is what lets `render()` take no
    arguments and return the same string every time."""
    assert render() == PAGE


def test_the_touch_layout_switches_to_character_only():
    assert 'href="/avatar/" id="layout-switch">Character only</a>' in PAGE
    assert "orientation: portrait" in PAGE
    assert "min-height: 48px" in PAGE


def test_the_existing_chat_layout_has_large_touch_controls():
    assert "System status" in PAGE
    assert "Diary" in PAGE
    assert "min-height: 48px" in PAGE
    assert "width: 24px; height: 24px" in PAGE
