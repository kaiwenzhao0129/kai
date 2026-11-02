"""Every page leads back to Kai: the home page at `/`, not the old chat page."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import cookie_value
from kai.brain import Brain


@pytest.fixture
def client(config, adapter, memory, personality, planner, diary, tmp_path):
    secret = "a-token-for-this-test"
    app = create_app(
        config=replace(
            config,
            data_dir=tmp_path,
            backend=replace(config.backend, auth_token=secret),
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as c:
        c.cookies.set("kai_diary", cookie_value(secret))
        yield c


def test_talk_to_kai_on_the_console_goes_home(client) -> None:
    page = client.get("/console").text
    assert re.search(r'<a\b[^>]*href="/"[^>]*>Return to Kai</a>', page)
    assert 'href="/chat"' not in page


@pytest.mark.parametrize("path", ["/chat", "/diary"])
def test_the_other_pages_lead_home(client, path: str) -> None:
    page = client.get(path).text
    assert "href='/'" in page or 'href="/"' in page
