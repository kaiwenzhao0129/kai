"""Ollama adapter tests.

No server is involved: the adapter takes an injectable transport, so every
branch including the error paths is exercised deterministically.
"""

import urllib.error

import pytest

from kai.brain.adapters.ollama import OllamaAdapter
from kai.brain.messages import Message
from kai.errors import (
    AdapterUnavailableError,
    BrainError,
    BrainTimeoutError,
    ModelNotFoundError,
)

CHAT_RESPONSE = {
    "model": "qwen3:14b",
    "message": {"role": "assistant", "content": "a mini PC is small"},
    "eval_count": 64,
    "eval_duration": 2_000_000_000,  # 2s in nanoseconds
}


def _adapter(transport):
    return OllamaAdapter(model="qwen3:14b", transport=transport)


def test_complete_normalises_the_response() -> None:
    adapter = _adapter(lambda url, payload, timeout: CHAT_RESPONSE)
    completion = adapter.complete([Message(role="user", content="hi")])
    assert completion.text == "a mini PC is small"
    assert completion.model == "qwen3:14b"
    assert completion.tokens == 64
    assert completion.duration_s == 2.0
    assert completion.tokens_per_second == 32.0


def test_duration_uses_eval_duration_not_wall_clock() -> None:
    """Wall clock includes model load; eval_duration is generation only."""
    adapter = _adapter(lambda url, payload, timeout: CHAT_RESPONSE)
    completion = adapter.complete([Message(role="user", content="hi")])
    assert completion.duration_s == 2.0


def test_request_shape() -> None:
    seen = {}

    def transport(url, payload, timeout):
        seen["url"] = url
        seen["payload"] = payload
        return CHAT_RESPONSE

    _adapter(transport).complete([Message(role="user", content="hi")])
    assert seen["url"].endswith("/api/chat")
    assert seen["payload"]["stream"] is False
    assert seen["payload"]["messages"] == [{"role": "user", "content": "hi"}]


def test_empty_messages_rejected() -> None:
    adapter = _adapter(lambda url, payload, timeout: CHAT_RESPONSE)
    with pytest.raises(BrainError, match="empty message list"):
        adapter.complete([])


def _raises(exc):
    def transport(url, payload, timeout):
        raise exc

    return transport


def test_unreachable_server_raises_adapter_unavailable() -> None:
    adapter = _adapter(_raises(urllib.error.URLError("connection refused")))
    with pytest.raises(AdapterUnavailableError, match="cannot reach Ollama"):
        adapter.complete([Message(role="user", content="hi")])


def test_missing_model_raises_model_not_found() -> None:
    error = urllib.error.HTTPError("u", 404, "not found", {}, None)  # type: ignore[arg-type]
    adapter = _adapter(_raises(error))
    with pytest.raises(ModelNotFoundError, match="ollama pull"):
        adapter.complete([Message(role="user", content="hi")])


def test_other_http_error_raises_brain_error() -> None:
    error = urllib.error.HTTPError("u", 500, "boom", {}, None)  # type: ignore[arg-type]
    adapter = _adapter(_raises(error))
    with pytest.raises(BrainError, match="HTTP 500"):
        adapter.complete([Message(role="user", content="hi")])


def test_timeout_raises_brain_timeout() -> None:
    adapter = _adapter(_raises(TimeoutError()))
    with pytest.raises(BrainTimeoutError, match="did not respond"):
        adapter.complete([Message(role="user", content="hi")])


def test_available_is_false_when_unreachable_and_never_raises() -> None:
    adapter = _adapter(_raises(urllib.error.URLError("nope")))
    assert adapter.available() is False


def test_available_is_true_when_server_answers() -> None:
    adapter = _adapter(lambda url, payload, timeout: {"version": "0.32.15"})
    assert adapter.available() is True


def test_list_models() -> None:
    adapter = _adapter(
        lambda url, payload, timeout: {"models": [{"name": "qwen3:14b"}]}
    )
    assert adapter.list_models() == ["qwen3:14b"]


def test_list_models_unreachable_raises() -> None:
    adapter = _adapter(_raises(urllib.error.URLError("nope")))
    with pytest.raises(AdapterUnavailableError):
        adapter.list_models()


# --- thinking toggle ---------------------------------------------------------


def test_think_is_sent_when_configured() -> None:
    seen = {}

    def transport(url, payload, timeout):
        seen.update(payload)
        return CHAT_RESPONSE

    OllamaAdapter(model="m", think=False, transport=transport).complete(
        [Message(role="user", content="hi")]
    )
    assert seen["think"] is False


def test_think_is_omitted_when_none() -> None:
    seen = {}

    def transport(url, payload, timeout):
        seen.update(payload)
        return CHAT_RESPONSE

    OllamaAdapter(model="m", think=None, transport=transport).complete(
        [Message(role="user", content="hi")]
    )
    assert "think" not in seen


def test_backend_rejecting_think_retries_without_it() -> None:
    """A model with no thinking toggle must not surface as a hard failure."""
    calls: list[dict] = []

    def transport(url, payload, timeout):
        calls.append(dict(payload))
        if "think" in payload:
            raise urllib.error.HTTPError(
                url, 400, "does not support thinking", {}, None
            )  # type: ignore[arg-type]
        return CHAT_RESPONSE

    adapter = OllamaAdapter(model="m", think=False, transport=transport)
    assert adapter.complete([Message(role="user", content="hi")]).text
    assert len(calls) == 2
    assert "think" in calls[0] and "think" not in calls[1]

    # And it must not keep retrying on every subsequent call.
    calls.clear()
    adapter.complete([Message(role="user", content="hi")])
    assert len(calls) == 1


def test_unrelated_400_is_not_swallowed() -> None:
    def transport(url, payload, timeout):
        raise urllib.error.HTTPError(url, 400, "context length exceeded", {}, None)  # type: ignore[arg-type]

    adapter = OllamaAdapter(model="m", think=False, transport=transport)
    with pytest.raises(BrainError, match="HTTP 400"):
        adapter.complete([Message(role="user", content="hi")])
