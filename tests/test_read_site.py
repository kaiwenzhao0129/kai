"""read_site: GET only, the owner's named sites only (2026-09-29)."""

from __future__ import annotations

import io
import urllib.error

import pytest

from kai.config import ToolsConfig, parse_sites
from kai.errors import ConfigError, ToolInputError
from kai.tools.builtin import site_tools
from kai.tools.builtin.sites import MAX_CHARS, ReadSite


class _Response(io.BytesIO):
    def __init__(self, body: bytes, content_type: str, status: int = 200) -> None:
        super().__init__(body)
        self.status = status
        self.headers = {"Content-Type": content_type}


def _tool(body=b"{}", content_type="application/json", seen=None, raises=None):
    env = {"KAI_SITE_MEDIA_HEADER": "X-Emby-Token: abc"}
    sites = parse_sites(
        "media=https://media.kaiwenlab.com, status=https://lab.example/api",
        lambda key, default: env.get(key, default),
    )

    def opener(request, timeout=0):
        if seen is not None:
            seen["url"] = request.full_url
            seen["method"] = request.get_method()
            seen["headers"] = {k.lower(): v for k, v in request.header_items()}
        if raises is not None:
            raise raises
        return _Response(body, content_type)

    return ReadSite(sites, opener=opener)


def test_it_gets_a_path_under_a_named_site_with_its_credentials() -> None:
    seen: dict = {}
    result = _tool(b'{"ok": true}', seen=seen).run({"site": "media", "path": "/health"})
    assert seen["url"] == "https://media.kaiwenlab.com/health"
    assert seen["method"] == "GET"
    assert seen["headers"]["x-emby-token"] == "abc"
    assert result.ok and '"ok": true' in result.output
    # Quoted, never obeyed, and the credential is not in what the model sees.
    assert result.output.startswith("Content from media (outside content")
    assert "abc" not in result.output


def test_a_base_path_is_kept() -> None:
    seen: dict = {}
    _tool(seen=seen).run({"site": "status", "path": "v1/state"})
    assert seen["url"] == "https://lab.example/api/v1/state"


def test_html_is_reduced_to_text_and_capped() -> None:
    page = b"<html><script>evil()</script><p>Hello " + b"x" * 9000 + b"</p></html>"
    result = _tool(page, "text/html").run({"site": "media"})
    assert "evil" not in result.output and "Hello" in result.output
    assert result.data["truncated"] is True
    assert len(result.output) < MAX_CHARS + 120


def test_an_unknown_site_names_the_ones_that_exist() -> None:
    with pytest.raises(ToolInputError, match="media, status"):
        _tool().run({"site": "https://evil.example"})


@pytest.mark.parametrize(
    "path", ["../admin", "//evil.example/x", "/a b", "@evil.example", "/x#frag"]
)
def test_a_path_cannot_leave_the_site(path: str) -> None:
    with pytest.raises(ToolInputError, match="path"):
        _tool().run({"site": "media", "path": path})


def test_http_errors_and_dead_hosts_are_answers_not_crashes() -> None:
    refused = urllib.error.HTTPError("u", 401, "no", {}, None)  # type: ignore[arg-type]
    result = _tool(raises=refused).run({"site": "media", "path": "/x"})
    assert not result.ok and "401" in result.output
    dead = _tool(raises=urllib.error.URLError("no route"))
    assert "unreachable" in dead.run({"site": "media"}).output


def test_no_sites_means_no_tool() -> None:
    assert site_tools(ToolsConfig(enabled=True, allowed_paths=())) == ()


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        ("Bad Name=https://x.example", "bad site name"),
        ("x=ftp://x.example", "http"),
        ("x=not a url", "http"),
    ],
)
def test_a_bad_site_stops_startup(raw: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        parse_sites(raw, lambda key, default: default)
