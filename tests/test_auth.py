"""Authentication: fail-closed config, and the middleware that enforces it."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import COOKIE_NAME, cookie_value
from kai.brain import Brain
from kai.config import load_config
from kai.errors import ConfigError

TOKEN = "test-token-that-is-long-enough"


# -- fail closed --------------------------------------------------------------


def test_loopback_without_a_token_is_allowed() -> None:
    """The default deployment: unreachable from the network, so no secret."""
    config = load_config(environ={})
    assert config.backend.is_loopback
    assert config.backend.requires_auth is False


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "100.68.170.10"])
def test_routable_bind_without_a_token_refuses_to_start(host: str) -> None:
    """Warning is not enough; nobody reads a log they never open."""
    with pytest.raises(ConfigError, match="refusing to start"):
        load_config(environ={"KAI_BACKEND_HOST": host})


def test_routable_bind_with_a_token_is_allowed() -> None:
    config = load_config(
        environ={"KAI_BACKEND_HOST": "0.0.0.0", "KAI_AUTH_TOKEN": TOKEN}
    )
    assert config.backend.requires_auth


def test_tools_on_a_routable_bind_need_a_token() -> None:
    with pytest.raises(ConfigError, match="refusing to start"):
        load_config(
            environ={"KAI_BACKEND_HOST": "0.0.0.0", "KAI_TOOLS_ENABLED": "true"}
        )


def test_short_token_is_rejected() -> None:
    with pytest.raises(ConfigError, match="at least"):
        load_config(environ={"KAI_AUTH_TOKEN": "short"})


def test_empty_token_means_no_auth() -> None:
    assert load_config(environ={"KAI_AUTH_TOKEN": ""}).backend.auth_token is None


# -- middleware ---------------------------------------------------------------


@pytest.fixture
def secured(adapter, memory, tools):
    config = load_config(
        environ={"KAI_AUTH_TOKEN": TOKEN, "KAI_BRAIN_PROVIDER": "echo"}
    )
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt=""),
        memory=memory,
        tools=tools,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_request_without_credentials_is_401(secured) -> None:
    response = secured.post("/chat", json={"prompt": "hi"})
    assert response.status_code == 401
    assert response.json()["error"] == "AuthenticationError"
    assert response.headers["www-authenticate"] == "Bearer"


def test_request_with_credentials_succeeds(secured) -> None:
    assert (
        secured.post("/chat", json={"prompt": "hi"}, headers=_auth()).status_code == 200
    )


def test_signed_in_cookie_can_list_chats_but_cannot_mutate_memory(secured) -> None:
    secured.cookies.set(COOKIE_NAME, cookie_value(TOKEN))
    assert secured.get("/memory/conversations").status_code == 200
    assert secured.post("/memory/search", json={"query": "anything"}).status_code == 401


def test_signed_in_cookie_cannot_read_or_change_automatic_learning_setting(
    secured,
) -> None:
    secured.cookies.set(COOKIE_NAME, cookie_value(TOKEN))
    assert secured.get("/memory/learning").status_code == 401
    assert secured.put("/memory/learning", json={"enabled": False}).status_code == 401
    assert secured.get("/memory/learning", headers=_auth()).json() == {
        "enabled": True,
        "configured": True,
    }
    assert secured.put(
        "/memory/learning", json={"enabled": False}, headers=_auth()
    ).json() == {"enabled": False, "configured": True}


@pytest.mark.parametrize(
    "header",
    [
        {"Authorization": "Bearer wrong-token-but-long-enough"},
        {"Authorization": TOKEN},  # missing the scheme
        {"Authorization": "Basic " + TOKEN},
        {"Authorization": "Bearer "},
        {"X-Api-Key": TOKEN},
    ],
)
def test_malformed_or_wrong_credentials_are_401(secured, header) -> None:
    assert (
        secured.post("/chat", json={"prompt": "hi"}, headers=header).status_code == 401
    )


def test_health_is_open_so_a_supervisor_can_poll_it(secured) -> None:
    """It reveals a version string and nothing else."""
    assert secured.get("/health").status_code == 200


def test_every_other_endpoint_is_protected(secured) -> None:
    """Middleware, not a per-route dependency: the one someone forgets to add
    is the one that matters."""
    for method, path in [
        ("get", "/status"),
        ("get", "/tools"),
        ("post", "/tools/execute"),
        ("post", "/memory/search"),
        ("get", "/memory/recall"),
        ("post", "/memory/conversations"),
        ("post", "/chat/stream"),
        ("post", "/chat/voice"),
    ]:
        call = getattr(secured, method)
        response = call(path) if method == "get" else call(path, json={})
        assert response.status_code == 401, f"{method} {path} was not protected"


def test_open_backend_still_works_without_credentials(client) -> None:
    """No token configured means no middleware, for the loopback default."""
    assert client.get("/status").status_code == 200
