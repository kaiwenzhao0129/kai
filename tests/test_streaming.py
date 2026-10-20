"""Streaming: brain protocol, Ollama NDJSON parsing, and the SSE endpoint."""

from __future__ import annotations

import json
import urllib.error

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.brain.adapters import EchoAdapter, OllamaAdapter
from kai.brain.adapters.base import supports_streaming
from kai.brain.messages import Completion, Message
from kai.config import load_config
from kai.errors import (
    AdapterUnavailableError,
    BrainError,
    BrainTimeoutError,
    ModelNotFoundError,
)

# --- adapter capability ------------------------------------------------------


class NonStreamingAdapter:
    name = "nostream"
    model = "m"

    def complete(self, messages, tools=()):
        return Completion(text="whole answer", model="m")

    def available(self):
        return True

    def list_models(self):
        return ["m"]


def test_echo_adapter_streams() -> None:
    assert supports_streaming(EchoAdapter()) is True


def test_adapter_without_stream_is_detected() -> None:
    assert supports_streaming(NonStreamingAdapter()) is False


def test_brain_falls_back_to_one_fragment() -> None:
    """Callers need one code path, not two."""
    brain = Brain(NonStreamingAdapter(), system_prompt="")
    assert list(brain.stream("hi")) == ["whole answer"]
    assert brain.supports_streaming() is False


def test_brain_streams_fragments() -> None:
    brain = Brain(EchoAdapter(), system_prompt="")
    assert list(brain.stream("a b")) == ["echo:", " a", " b"]


# --- ollama NDJSON parsing ---------------------------------------------------


def _chunks(*items):
    def stream_transport(url, payload, timeout):
        yield from items

    return stream_transport


def test_ollama_stream_yields_content() -> None:
    adapter = OllamaAdapter(
        model="m",
        stream_transport=_chunks(
            {"message": {"content": "Hel"}},
            {"message": {"content": "lo"}},
            {"message": {"content": ""}, "done": True},
        ),
    )
    assert list(adapter.stream([Message(role="user", content="hi")])) == [
        "Hel",
        "lo",
    ]


def test_ollama_stream_stops_at_done() -> None:
    adapter = OllamaAdapter(
        model="m",
        stream_transport=_chunks(
            {"message": {"content": "a"}},
            {"message": {"content": "b"}, "done": True},
            {"message": {"content": "SHOULD NOT APPEAR"}},
        ),
    )
    assert list(adapter.stream([Message(role="user", content="hi")])) == ["a", "b"]


def test_ollama_stream_sends_stream_true_and_think() -> None:
    seen = {}

    def stream_transport(url, payload, timeout):
        seen.update(payload)
        yield {"message": {"content": "x"}, "done": True}

    adapter = OllamaAdapter(model="m", think=False, stream_transport=stream_transport)
    list(adapter.stream([Message(role="user", content="hi")]))
    assert seen["stream"] is True
    assert seen["think"] is False


def test_ollama_stream_rejects_empty_messages() -> None:
    adapter = OllamaAdapter(model="m", stream_transport=_chunks())
    with pytest.raises(BrainError, match="empty message list"):
        list(adapter.stream([]))


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (TimeoutError(), BrainTimeoutError),
        (urllib.error.URLError("refused"), AdapterUnavailableError),
        (
            urllib.error.HTTPError("u", 404, "nope", {}, None),
            ModelNotFoundError,
        ),
        (urllib.error.HTTPError("u", 500, "boom", {}, None), BrainError),
    ],
)
def test_ollama_stream_translates_errors(raised, expected) -> None:
    def stream_transport(url, payload, timeout):
        raise raised
        yield  # pragma: no cover - unreachable, makes this a generator

    adapter = OllamaAdapter(model="m", stream_transport=stream_transport)
    with pytest.raises(expected):
        list(adapter.stream([Message(role="user", content="hi")]))


# --- SSE endpoint ------------------------------------------------------------


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in lines:
            events.append((lines["event"], json.loads(lines.get("data", "{}"))))
    return events


def _client(adapter):
    app = create_app(load_config(environ={}), Brain(adapter, system_prompt=""))
    return TestClient(app, raise_server_exceptions=False)


def test_sse_emits_tokens_then_done() -> None:
    with _client(EchoAdapter()) as client:
        response = client.post("/chat/stream", json={"prompt": "a b"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(response.text)
    assert [name for name, _ in events] == [
        "start",
        "token",
        "token",
        "token",
        "done",
    ]
    assert "".join(data["text"] for name, data in events if name == "token") == (
        "echo: a b"
    )
    done = events[-1][1]
    assert done["route"]["model"] == "echo"
    assert "node" in done["route"]


def test_sse_reports_failure_as_an_error_event() -> None:
    """After headers are sent the status cannot change, so errors are events."""

    class Failing:
        name = "failing"
        model = "m"

        def complete(self, messages, tools=()):
            raise AdapterUnavailableError("ollama is down")

        def stream(self, messages, tools=()):
            raise AdapterUnavailableError("ollama is down")
            yield  # pragma: no cover

        def available(self):
            return False

        def list_models(self):
            return []

    with _client(Failing()) as client:
        response = client.post("/chat/stream", json={"prompt": "hi"})
    assert response.status_code == 200
    events = _parse_sse(response.text)
    assert [name for name, _ in events] == ["start", "error"]
    payload = events[-1][1]
    assert payload["error"] == "AdapterUnavailableError"
    assert payload["status"] == 503
    assert "Ollama" in payload["hint"]


def test_sse_validates_input_before_streaming() -> None:
    with _client(EchoAdapter()) as client:
        assert client.post("/chat/stream", json={}).status_code == 422


def test_non_streaming_backend_sends_one_token_frame() -> None:
    with _client(NonStreamingAdapter()) as client:
        events = _parse_sse(client.post("/chat/stream", json={"prompt": "hi"}).text)
    assert [name for name, _ in events] == ["start", "token", "done"]
    assert events[1][1]["text"] == "whole answer"


def test_status_reports_streaming_capability() -> None:
    with _client(EchoAdapter()) as client:
        assert client.get("/status").json()["brain_streaming"] is True
    with _client(NonStreamingAdapter()) as client:
        assert client.get("/status").json()["brain_streaming"] is False
