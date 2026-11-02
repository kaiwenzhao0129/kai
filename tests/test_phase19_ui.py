"""The room and operations book remain one usable interface."""

from kai.backend.auth import COOKIE_POSTS
from kai.backend.home_page import _BODY, _GAME_STYLE, _JS, PAGE
from kai.backend.ui_theme import THEME_STYLE


def test_room_keeps_kai_primary_and_moves_configuration_out_of_chat():
    stage, conversation, settings = (
        _BODY.index('class="glass stage"'),
        _BODY.index('id="conversation-panel"'),
        _BODY.index('id="settings-panel"'),
    )
    assert stage < conversation < settings
    for heading in ("Conversation", "A little affection", "Time together"):
        assert heading in _BODY[stage:conversation]
    for control in ("chat-toggle", "quick-mic", "quiet-toggle", "activity-toggle"):
        assert f'id="{control}"' in _BODY[stage:conversation]
    chat_markup = _BODY[conversation:settings]
    assert 'id="deep-think"' in chat_markup
    for setting in ("voice-rate", "device-id", "camera-mode", "layout-mode"):
        assert f'id="{setting}"' not in chat_markup
        assert f'id="{setting}"' in _BODY[settings:]


def test_touch_actions_have_feedback_without_creating_chat_turns():
    handler = _JS.split('document.querySelectorAll("[data-touch]")', 1)[1].split(
        "const cameraMode",
        1,
    )[0]
    assert "window.KaiBody?.pat()" in handler
    assert "window.KaiBody?.ask(action)" in handler
    assert "showTouchFeedback(" in handler
    assert "bubble(" not in handler and "fetch(" not in handler
    assert "[hidden] { display:none !important; }" in _GAME_STYLE
    assert 'aria-controls="conversation-panel"' in _BODY
    assert 'aria-label="Choose conversation layout"' in _BODY


def test_shared_theme_console_privacy_and_approval_boundary(client, memory):
    memory.store("PRIVATE-PHASE19-CANARY")
    home = client.get("/").text
    console = client.get("/console").text
    assert THEME_STYLE in PAGE and THEME_STYLE in console
    assert "PRIVATE-PHASE19-CANARY" not in console
    for section in ("overview", "systems", "activity", "approvals"):
        assert f'id="{section}"' in console
    assert 'id="approval-credentials"' in console
    assert "/runs/1/approve" not in COOKIE_POSTS
    assert "prefers-reduced-motion" in home and "prefers-reduced-motion" in console


def test_wardrobe_opens_in_the_settings_surface_without_covering_kai(client):
    actions = _BODY.split('class="room-actions"', 1)[1].split("</header>", 1)[0]
    assert actions.index('href="/console"') < actions.index('id="wardrobe-open"')
    assert actions.index('id="wardrobe-open"') < actions.index('id="settings-open"')
    look = _BODY.split('id="settings-look"', 1)[1].split('id="settings-voice"', 1)[0]
    assert 'id="wardrobe-dock"' in look
    assert 'hudContainer: document.getElementById("wardrobe-dock")' in PAGE
    assert "#settings-panel #wardrobe-dock .kai-hud.docked:not(.collapsed)" in PAGE

    hud = client.get("/avatar/wardrobe/hud.js").text
    assert ".kai-hud.docked{position:relative;top:auto;right:auto" in hud
