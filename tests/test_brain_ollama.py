"""Ollama adapter tests.

No server is involved: the adapter takes an injectable transport, so every
branch including the error paths is exercised deterministically.
"""

import urllib.error

import pytest

from kai.brain.adapters.ollama import OllamaAdapter
from kai.brain.messages import Message
from kai.config import GenerationConfig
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


# --- generation options ------------------------------------------------------


def _seen_payload(adapter: OllamaAdapter, seen: dict) -> dict:
    adapter.complete([Message(role="user", content="hi")])
    return seen["payload"]


def _recording():
    seen: dict = {}

    def transport(url, payload, timeout):
        seen["url"] = url
        seen["payload"] = dict(payload)
        return CHAT_RESPONSE

    return seen, transport


def test_generation_settings_are_translated_to_ollama_names() -> None:
    """Kai's config says `context_tokens`; only this file says `num_ctx`."""
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m",
        generation=GenerationConfig(context_tokens=8192, max_output_tokens=256),
        transport=transport,
    )
    options = _seen_payload(adapter, seen)["options"]
    assert options["num_ctx"] == 8192
    assert options["num_predict"] == 256


def test_the_context_window_is_always_sent() -> None:
    """The whole point: Ollama's default window is small, and silently drops
    the front of an over-long prompt — which is the system prompt."""
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m", generation=GenerationConfig(), transport=transport
    )
    assert "num_ctx" in _seen_payload(adapter, seen)["options"]


def test_unset_sampling_options_are_omitted_not_nulled() -> None:
    """None means "leave the model's own default alone". Sending null would
    override Qwen's Modelfile with nothing."""
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m", generation=GenerationConfig(), transport=transport
    )
    options = _seen_payload(adapter, seen)["options"]
    for absent in ("temperature", "top_p", "repeat_penalty", "seed", "num_predict"):
        assert absent not in options


def test_sampling_options_are_sent_when_set() -> None:
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m",
        generation=GenerationConfig(temperature=0.4, top_p=0.9, seed=7),
        transport=transport,
    )
    options = _seen_payload(adapter, seen)["options"]
    assert options == {"num_ctx": 16384, "temperature": 0.4, "top_p": 0.9, "seed": 7}


def test_reserve_tokens_are_not_sent_to_the_backend() -> None:
    """The split between prompt and answer is Kai's bookkeeping."""
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m",
        generation=GenerationConfig(reserve_tokens=999),
        transport=transport,
    )
    assert "999" not in str(_seen_payload(adapter, seen))


def test_no_generation_config_sends_no_options() -> None:
    """An adapter built without settings must behave exactly as before."""
    seen, transport = _recording()
    adapter = OllamaAdapter(model="m", transport=transport)
    payload = _seen_payload(adapter, seen)
    assert "options" not in payload
    assert "keep_alive" not in payload


# --- residency ---------------------------------------------------------------


def test_keep_alive_is_sent_with_every_request() -> None:
    """Residency is worth more than every sampling knob combined: reloading
    9.5 GB costs about 7 s, measured - long enough to be worth avoiding."""
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m",
        generation=GenerationConfig(keep_alive="1h"),
        transport=transport,
    )
    assert _seen_payload(adapter, seen)["keep_alive"] == "1h"


def test_a_numeric_keep_alive_goes_on_the_wire_as_a_number() -> None:
    """Ollama accepts a duration string or a number of seconds, and will not
    take one spelled as the other:

        keep_alive: "-1"   HTTP 400   time: missing unit in duration "-1"
        keep_alive: -1     HTTP 200

    Configuration arrives as a string because environment variables are, so
    without the conversion every single request fails. It did, once, and no
    test noticed - this adapter talks to a fake that accepts any JSON at all,
    which is precisely the class of bug that only a real server can find.
    """
    for configured, expected in (("-1", -1), ("0", 0), ("1h", "1h"), ("5m", "5m")):
        seen, transport = _recording()
        adapter = OllamaAdapter(
            model="m",
            generation=GenerationConfig(keep_alive=configured),
            transport=transport,
        )
        sent = _seen_payload(adapter, seen)["keep_alive"]
        assert sent == expected
        assert type(sent) is type(expected), f"{configured!r} sent as {type(sent)}"


def test_keep_alive_can_be_left_to_the_server() -> None:
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m", generation=GenerationConfig(keep_alive=None), transport=transport
    )
    assert "keep_alive" not in _seen_payload(adapter, seen)


def test_streaming_sends_the_same_options_as_a_unary_call() -> None:
    """Streaming and unary requests must not drift into different settings."""
    seen: dict = {}

    def stream_transport(url, payload, timeout):
        seen["payload"] = dict(payload)
        yield {"message": {"content": "hi"}, "done": True}

    adapter = OllamaAdapter(
        model="m",
        generation=GenerationConfig(temperature=0.4, keep_alive="1h"),
        stream_transport=stream_transport,
    )
    list(adapter.stream([Message(role="user", content="hi")]))
    assert seen["payload"]["options"]["temperature"] == 0.4
    assert seen["payload"]["keep_alive"] == "1h"
    assert seen["payload"]["stream"] is True


# --- preloading --------------------------------------------------------------


def test_warm_loads_the_model_without_generating() -> None:
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m", generation=GenerationConfig(), transport=transport
    )
    assert adapter.warm() is True
    assert seen["url"].endswith("/api/chat")
    assert seen["payload"]["messages"] == []
    assert seen["payload"]["keep_alive"] == -1


def test_warm_loads_at_the_window_it_will_use() -> None:
    """Ollama reloads when num_ctx changes, so preloading at a different size
    would pay the load cost twice."""
    seen, transport = _recording()
    adapter = OllamaAdapter(
        model="m",
        generation=GenerationConfig(context_tokens=4096),
        transport=transport,
    )
    adapter.warm()
    assert seen["payload"]["options"]["num_ctx"] == 4096


def test_warm_never_raises_and_reports_failure() -> None:
    """A failed preload is a slow first answer, not a backend that will not
    start."""
    adapter = OllamaAdapter(
        model="m",
        generation=GenerationConfig(),
        transport=_raises(urllib.error.URLError("refused")),
    )
    assert adapter.warm() is False


def test_warm_survives_a_backend_that_rejects_empty_messages() -> None:
    """An Ollama version that declines the preload form must degrade to the
    old behaviour, not crash at startup."""
    error = urllib.error.HTTPError("u", 400, "messages required", {}, None)  # type: ignore[arg-type]
    adapter = OllamaAdapter(
        model="m", generation=GenerationConfig(), transport=_raises(error)
    )
    assert adapter.warm() is False


# --- measurement -------------------------------------------------------------


def test_prompt_token_count_is_carried_back() -> None:
    """Ground truth for the brain's estimate — without it, the budget is a
    number nobody ever checks."""
    adapter = _adapter(
        lambda url, payload, timeout: {**CHAT_RESPONSE, "prompt_eval_count": 812}
    )
    completion = adapter.complete([Message(role="user", content="hi")])
    assert completion.prompt_tokens == 812


def test_missing_prompt_token_count_is_not_an_error() -> None:
    adapter = _adapter(lambda url, payload, timeout: CHAT_RESPONSE)
    assert adapter.complete([Message(role="user", content="hi")]).prompt_tokens is None


def test_stream_reports_generation_speed(caplog) -> None:
    """Streaming is the path a user waits on; it must not be the one path with
    no performance record."""

    def stream_transport(url, payload, timeout):
        yield {"message": {"content": "hi"}}
        yield {
            "done": True,
            "eval_count": 150,
            "eval_duration": 2_000_000_000,
            "prompt_eval_count": 40,
        }

    adapter = OllamaAdapter(model="m", stream_transport=stream_transport)
    with caplog.at_level("INFO"):
        list(adapter.stream([Message(role="user", content="hi")]))
    assert "75.0 tok/s" in caplog.text


# --- embeddings --------------------------------------------------------------

EMBED_RESPONSE = {"model": "embed-model", "embeddings": [[0.1, 0.2], [0.3, 0.4]]}


def test_embed_batches_every_text_into_one_request() -> None:
    """One round trip rather than one per memory — which is what makes
    backfilling a database of them tolerable."""
    seen, transport = _recording()

    def embed_transport(url, payload, timeout):
        seen["url"], seen["payload"] = url, dict(payload)
        return EMBED_RESPONSE

    adapter = OllamaAdapter(
        model="m", embed_model="embed-model", transport=embed_transport
    )
    vectors = adapter.embed(["first", "second"])
    assert seen["url"].endswith("/api/embed")
    assert seen["payload"]["input"] == ["first", "second"]
    assert seen["payload"]["model"] == "embed-model"
    assert vectors == [[0.1, 0.2], [0.3, 0.4]]


def test_embed_uses_the_embedding_model_not_the_chat_model() -> None:
    seen = {}

    def transport(url, payload, timeout):
        seen.update(payload)
        return EMBED_RESPONSE

    OllamaAdapter(
        model="qwen3:14b", embed_model="embed-model", transport=transport
    ).embed(["a", "b"])
    assert seen["model"] == "embed-model"


def test_embed_keeps_its_model_resident_too() -> None:
    seen = {}

    def transport(url, payload, timeout):
        seen.update(payload)
        return EMBED_RESPONSE

    OllamaAdapter(
        model="m",
        embed_model="embed-model",
        generation=GenerationConfig(keep_alive="1h"),
        transport=transport,
    ).embed(["a", "b"])
    assert seen["keep_alive"] == "1h"


def test_embed_without_a_model_configured_is_an_error() -> None:
    adapter = OllamaAdapter(model="m", transport=lambda u, p, t: EMBED_RESPONSE)
    with pytest.raises(BrainError, match="no embedding model"):
        adapter.embed(["hi"])


def test_embedding_nothing_costs_no_request() -> None:
    def transport(url, payload, timeout):
        raise AssertionError("should not have been called")

    assert (
        OllamaAdapter(model="m", embed_model="e", transport=transport).embed([]) == []
    )


def test_a_missing_embedding_model_says_how_to_pull_it() -> None:
    error = urllib.error.HTTPError("u", 404, "not found", {}, None)  # type: ignore[arg-type]
    adapter = OllamaAdapter(
        model="m", embed_model="embed-model", transport=_raises(error)
    )
    with pytest.raises(ModelNotFoundError, match="ollama pull embed-model"):
        adapter.embed(["hi"])


def test_a_short_embed_response_is_refused() -> None:
    """Silently returning fewer vectors than inputs would pair each memory with
    the wrong one."""
    adapter = OllamaAdapter(
        model="m",
        embed_model="embed-model",
        transport=lambda u, p, t: {"embeddings": [[0.1]]},
    )
    with pytest.raises(BrainError, match="got 1"):
        adapter.embed(["first", "second"])


def test_the_legacy_single_vector_response_is_accepted() -> None:
    """Older Ollama returned `embedding`, singular."""
    adapter = OllamaAdapter(
        model="m",
        embed_model="embed-model",
        transport=lambda u, p, t: {"embedding": [0.1, 0.2]},
    )
    assert adapter.embed(["one"]) == [[0.1, 0.2]]
