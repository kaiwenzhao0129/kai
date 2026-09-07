"""Client tests. No Qt, no network: the opener is injected."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from kai.frontend.client import BackendClient, BackendError, Turn


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _opener(body: bytes | str):
    payload = body.encode() if isinstance(body, str) else body

    def opener(request, timeout=None):
        return FakeResponse(payload)

    return opener


def _raising(exc):
    def opener(request, timeout=None):
        raise exc

    return opener


def test_health_true() -> None:
    client = BackendClient(opener=_opener(json.dumps({"status": "ok"})))
    assert client.health() is True


def test_health_never_raises() -> None:
    client = BackendClient(opener=_raising(urllib.error.URLError("down")))
    assert client.health() is False


def test_status_parsed() -> None:
    body = json.dumps(
        {
            "version": "1.0.0",
            "environment": "production",
            "brain_provider": "ollama",
            "brain_model": "qwen3:14b",
            "brain_available": True,
            "brain_streaming": True,
            "modules": [],
        }
    )
    status = BackendClient(opener=_opener(body)).status()
    assert status.model == "qwen3:14b"
    assert status.available and status.streaming


def test_unreachable_backend_explains_itself() -> None:
    client = BackendClient(opener=_raising(urllib.error.URLError("refused")))
    with pytest.raises(BackendError, match="kai-backend"):
        client.status()


def test_http_error_surfaces_detail_and_hint() -> None:
    body = json.dumps({"detail": "model missing", "hint": "pull it"}).encode()
    error = urllib.error.HTTPError("u", 503, "err", {}, io.BytesIO(body))  # type: ignore[arg-type]
    client = BackendClient(opener=_raising(error))
    with pytest.raises(BackendError) as caught:
        client.status()
    assert str(caught.value) == "model missing"
    assert caught.value.status == 503
    assert caught.value.hint == "pull it"


SSE = (
    "event: token\n"
    'data: {"text": "Hel"}\n'
    "\n"
    "event: token\n"
    'data: {"text": "lo"}\n'
    "\n"
    "event: done\n"
    'data: {"model": "m", "provider": "p"}\n'
    "\n"
)


def test_stream_yields_fragments() -> None:
    client = BackendClient(opener=_opener(SSE))
    assert list(client.stream_chat("hi")) == ["Hel", "lo"]


def test_stream_raises_on_error_event() -> None:
    """An error event must not be mistaken for content."""
    sse = (
        "event: token\n"
        'data: {"text": "partial"}\n'
        "\n"
        "event: error\n"
        'data: {"detail": "ollama is down", "status": 503, "hint": "start it"}\n'
        "\n"
    )
    client = BackendClient(opener=_opener(sse))
    stream = client.stream_chat("hi")
    assert next(stream) == "partial"
    with pytest.raises(BackendError, match="ollama is down") as caught:
        next(stream)
    assert caught.value.status == 503


def test_history_is_sent() -> None:
    seen = {}

    def opener(request, timeout=None):
        seen["payload"] = json.loads(request.data)
        return FakeResponse(SSE.encode())

    client = BackendClient(opener=opener)
    list(client.stream_chat("second", history=[Turn("user", "first")]))
    assert seen["payload"]["history"] == [{"role": "user", "content": "first"}]
    assert seen["payload"]["prompt"] == "second"


# -- conversations, so a person can go back to one ---------------------------


def test_it_lists_conversations_most_recent_first():
    """The desktop client could start a conversation and never return to one:
    nothing listed them, so "Kai remembers" was true of the server and invisible
    in the only client anybody used."""
    body = json.dumps(
        [
            {
                "id": 7,
                "title": "the move",
                "started_at": "2026-09-05T10:00:00",
                "turn_count": 12,
            },
            {
                "id": 3,
                "title": None,
                "started_at": "2026-09-01T09:00:00",
                "turn_count": 1,
            },
        ]
    )
    client = BackendClient(opener=_opener(body))

    conversations = client.conversations()

    assert [c.id for c in conversations] == [7, 3]
    assert conversations[0].label() == "the move"


def test_an_untitled_conversation_still_has_a_handle():
    """ "12 turns - 2026-09-05" is a better handle than "conversation 7", and the
    server does not invent titles."""
    body = json.dumps(
        [
            {
                "id": 3,
                "title": None,
                "started_at": "2026-09-05T09:00:00",
                "turn_count": 12,
            }
        ]
    )
    client = BackendClient(opener=_opener(body))

    assert client.conversations()[0].label() == "12 turns - 2026-09-05"


def test_one_turn_reads_as_singular():
    body = json.dumps(
        [
            {
                "id": 3,
                "title": None,
                "started_at": "2026-09-05T09:00:00",
                "turn_count": 1,
            }
        ]
    )
    client = BackendClient(opener=_opener(body))

    assert "1 turn -" in client.conversations()[0].label()


def test_it_reads_a_conversation_back():
    body = json.dumps(
        [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hello yourself"},
        ]
    )
    client = BackendClient(opener=_opener(body))

    turns = client.history(7)

    assert [(t.role, t.content) for t in turns] == [
        ("user", "hello"),
        ("assistant", "hello yourself"),
    ]


# -- the non-streaming path, which is the one that can use tools -------------


def test_chat_reports_which_model_answered_and_what_was_degraded():
    """Modules 22 and 30 made the backend say both, and the only client a person
    used threw both away."""
    body = json.dumps(
        {
            "text": "an answer",
            "model": "qwen3:14b",
            "route": {
                "node": "local",
                "reason": "nearest node that can serve",
                "fell_back": False,
            },
            "degraded": ["memory"],
            "recalled": 0,
            "pending_tool": None,
        }
    )
    client = BackendClient(opener=_opener(body))

    answer = client.chat("hello")

    assert answer.text == "an answer"
    assert answer.model == "qwen3:14b"
    assert "nearest node" in answer.route_reason
    assert answer.degraded == ("memory",)


def test_chat_surfaces_a_write_waiting_for_a_person():
    """The reason a client needs the non-streaming path at all: `/chat/stream`
    does not run the agent loop, so a tool call can only arrive this way."""
    body = json.dumps(
        {
            "text": "",
            "model": "qwen3:14b",
            "stopped": "confirmation_required",
            "pending_tool": {"tool": "write_file", "summary": "Run write_file..."},
        }
    )
    client = BackendClient(opener=_opener(body))

    answer = client.chat("tidy my notes", use_tools=True)

    assert answer.pending_tool["tool"] == "write_file"


# -- running a write a person approved ---------------------------------------


def test_run_confirmed_mints_a_token_then_spends_it():
    """Two requests, because that is the design. The first mints a token and is
    refused with 409; the same call carrying it runs. A model can name a tool,
    and only the second request runs it."""
    sent = []

    def opener(request, timeout=None):
        sent.append(json.loads(request.data))
        if len(sent) == 1:
            raise urllib.error.HTTPError(
                request.full_url,
                409,
                "Conflict",
                {},
                io.BytesIO(
                    json.dumps(
                        {
                            "error": "ConfirmationRequiredError",
                            "confirmation_token": "tok-123",
                            "summary": "Run write_file...",
                        }
                    ).encode()
                ),
            )
        return FakeResponse(
            json.dumps({"tool": "write_file", "ok": True, "output": "written"}).encode()
        )

    output = BackendClient(opener=opener).run_confirmed(
        "write_file", {"path": "/tmp/x", "content": "hi"}
    )

    assert output == "written"
    assert sent[0].get("confirmation") is None, "the first call must not carry a token"
    assert sent[1]["confirmation"] == "tok-123"
    assert sent[1]["arguments"] == sent[0]["arguments"], (
        "what runs must be what the person approved"
    )


def test_a_read_only_tool_needs_no_second_request():
    body = json.dumps({"tool": "system_status", "ok": True, "output": "fine"})
    client = BackendClient(opener=_opener(body))

    assert client.run_confirmed("system_status", {}) == "fine"
