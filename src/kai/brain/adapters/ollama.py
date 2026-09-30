"""Ollama backend, over its HTTP API.

Uses `urllib` from the standard library rather than `requests` or `httpx`. The
whole surface used here is one POST and one GET of JSON; adding an HTTP library
for that would be the first runtime dependency in the project, and it would not
earn its place.

The transport is injectable so tests exercise this adapter without a server.
"""

from __future__ import annotations

import itertools
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from kai.brain.messages import Completion, Message, ToolCall
from kai.config import GenerationConfig
from kai.errors import (
    AdapterUnavailableError,
    BrainError,
    BrainTimeoutError,
    ModelNotFoundError,
)
from kai.logging import get_logger

log = get_logger(__name__)

Transport = Callable[[str, dict[str, Any] | None, float], dict[str, Any]]

# Streaming needs its own transport: the response is newline-delimited JSON
# read incrementally, not one document. Injectable for the same reason as the
# unary one - so streaming is tested without a server.
StreamTransport = Callable[[str, dict[str, Any], float], Iterator[dict[str, Any]]]


def _http_json_stream(
    url: str, payload: dict[str, Any], timeout: float
) -> Iterator[dict[str, Any]]:
    """POST and yield each NDJSON line as it arrives."""
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw_line in response:
            line = raw_line.strip()
            if line:
                yield json.loads(line.decode("utf-8"))


def _http_json(url: str, payload: dict[str, Any] | None, timeout: float) -> dict:
    """POST json when payload is given, else GET. Returns the decoded body."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data else "GET",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


_IN_FLIGHT: dict[int, dict[str, Any]] = {}
_IN_FLIGHT_LOCK = threading.Lock()
_FLIGHT_IDS = itertools.count(1)


@contextmanager
def _in_flight(base_url: str, model: str) -> Iterator[dict[str, Any]]:
    """Record that a request to this model is open, for as long as it is.

    Ollama has no "loading" state to ask for: a request to a model that is not
    resident simply takes ten seconds longer. The only place that knows a load
    is happening is the caller that is waiting on it - here."""
    key = next(_FLIGHT_IDS)
    entry = {
        "base_url": base_url,
        "model": model,
        "since": time.time(),
        "answering": False,
    }
    with _IN_FLIGHT_LOCK:
        _IN_FLIGHT[key] = entry
    try:
        yield entry
    finally:
        with _IN_FLIGHT_LOCK:
            _IN_FLIGHT.pop(key, None)


def in_flight() -> list[dict[str, Any]]:
    """Requests open right now: which model, since when, and whether the first
    token has arrived. For the console's compute strip."""
    with _IN_FLIGHT_LOCK:
        return [dict(entry) for entry in _IN_FLIGHT.values()]


# Kai's provider-neutral names on the left, Ollama's on the right. This table
# is the whole reason `GenerationConfig` does not say `num_ctx`: the next
# backend gets its own table rather than a rename across the codebase.
OPTION_NAMES: dict[str, str] = {
    "context_tokens": "num_ctx",
    "max_output_tokens": "num_predict",
    "temperature": "temperature",
    "top_p": "top_p",
    "repeat_penalty": "repeat_penalty",
    "repeat_window": "repeat_last_n",
    "seed": "seed",
}


def _keep_alive(value: str) -> str | int:
    """The wire form of a keep-alive setting.

    Ollama accepts either a duration *string* (`5m`, `1h`) or a *number* of
    seconds, where negative means never unload. Those are different JSON types
    and it does not accept one spelled as the other:

        keep_alive: "-1"   HTTP 400   time: missing unit in duration "-1"
        keep_alive: -1     HTTP 200

    Configuration arrives as a string because environment variables are
    strings, so the numeric case has to be converted here or every request
    fails. It failed exactly that way once - and not in the test suite, which
    talks to a fake adapter that will accept any JSON at all.
    """
    try:
        return int(value)
    except ValueError:
        return value


def build_options(generation: GenerationConfig | None) -> dict[str, Any]:
    """Translate generation settings into Ollama's `options` object.

    `None` fields are omitted rather than sent as null, which is what makes
    them mean "leave the model's own default alone" - Ollama would read an
    explicit null as a value and complain.

    `reserve_tokens` is absent on purpose: it divides the window between prompt
    and answer, which is Kai's bookkeeping and not something the server needs
    to know.
    """
    if generation is None:
        return {}
    return {
        remote: value
        for local, remote in OPTION_NAMES.items()
        if (value := getattr(generation, local)) is not None
    }


class OllamaAdapter:
    """Talks to an Ollama server.

    Note on model loading: on a machine where the GPU sits behind a narrow PCIe
    link, the first request after the model is evicted pays a large load cost
    (about 7 s for a 9.5 GB model, measured). That is why `timeout` defaults
    generously and why the server should be configured to keep models resident.
    """

    name = "ollama"

    def __init__(
        self,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 120.0,
        think: bool | None = False,
        generation: GenerationConfig | None = None,
        embed_model: str | None = None,
        transport: Transport = _http_json,
        stream_transport: StreamTransport = _http_json_stream,
    ) -> None:
        self.model = model
        self.embed_model = embed_model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.think = think
        self.generation = generation
        self.options = build_options(generation)
        self.keep_alive = generation.keep_alive if generation else None
        self._transport = transport
        self._stream_transport = stream_transport
        # Flipped permanently if the server rejects the field, so the retry
        # below happens at most once per adapter rather than every call.
        self._think_supported = True

    def _payload(
        self,
        messages: Sequence[Message],
        *,
        stream: bool,
        tools: Sequence[dict[str, Any]] = (),
    ) -> dict[str, Any]:
        """The request body, built one way for both call styles.

        Streaming and unary requests differ in exactly one field, so building
        them separately is how the two quietly drift into being configured
        differently - which is the kind of bug that shows up as "it behaves
        oddly when streaming" months later.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.as_dict() for m in messages],
            "stream": stream,
        }
        if tools:
            payload["tools"] = list(tools)
        if self.options:
            payload["options"] = dict(self.options)
        if self.keep_alive is not None:
            payload["keep_alive"] = _keep_alive(self.keep_alive)
        if self.think is not None and self._think_supported:
            payload["think"] = self.think
        return payload

    def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]] = (),
    ) -> Completion:
        if not messages:
            raise BrainError("cannot complete an empty message list")

        payload = self._payload(messages, stream=False, tools=tools)
        started = time.monotonic()

        try:
            with _in_flight(self.base_url, self.model):
                body = self._post_chat(payload)
        except TimeoutError as exc:
            # socket.timeout is an alias of TimeoutError since 3.10, so one
            # clause covers both urllib and raw socket timeouts.
            raise BrainTimeoutError(
                f"{self.model} did not respond within {self.timeout}s"
            ) from exc
        except urllib.error.HTTPError as exc:
            detail = _read_error(exc)
            if exc.code == 404:
                raise ModelNotFoundError(
                    f"Ollama has no model {self.model!r}. "
                    f"Pull it with: ollama pull {self.model}"
                ) from exc
            raise BrainError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise AdapterUnavailableError(
                f"cannot reach Ollama at {self.base_url}: {exc.reason}"
            ) from exc

        elapsed = time.monotonic() - started
        text = (body.get("message") or {}).get("content", "")
        tokens = body.get("eval_count")

        # Ollama reports eval_duration in nanoseconds. Prefer it over wall
        # clock, which includes model load time and would understate speed.
        eval_ns = body.get("eval_duration")
        duration = eval_ns / 1e9 if eval_ns else elapsed

        prompt_ns = body.get("prompt_eval_duration")
        prompt_duration = prompt_ns / 1e9 if prompt_ns else None

        log.debug(
            "ollama completion: model=%s tokens=%s duration=%.2fs "
            "prompt_tokens=%s prompt_duration=%s",
            self.model,
            tokens,
            duration,
            body.get("prompt_eval_count"),
            f"{prompt_duration:.2f}s" if prompt_duration else "n/a",
        )
        return Completion(
            text=text,
            model=body.get("model", self.model),
            tokens=tokens,
            duration_s=duration,
            prompt_tokens=body.get("prompt_eval_count"),
            prompt_duration_s=prompt_duration,
            tool_calls=_parse_tool_calls(body),
            raw=body,
        )

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]] = (),
    ) -> Generator[str, None, Completion]:
        """Yield content fragments as Ollama produces them, then return the
        whole completion.

        Errors are translated exactly as in `complete()`. Note they can only be
        raised before the first fragment is yielded — once a caller has started
        consuming, a mid-stream failure surfaces as a truncated response, which
        is why the backend sends an explicit error event.

        **The return value is the point of the `tools` argument.** A generator's
        return reaches the caller through `yield from`, so a consumer that only
        wants text writes exactly what it wrote before and a consumer that needs
        to know whether the model asked for a tool can have that too. This used
        to yield strings and nothing else, and the comment below said so:
        *"there is nowhere to return them"*. There is now.

        A streamed generation that names a tool typically emits little or no
        text — Ollama reports the call in a structured field, not in the token
        stream — so what a caller streams to a person stays the answer rather
        than the machinery.
        """
        if not messages:
            raise BrainError("cannot stream an empty message list")

        payload = self._payload(messages, stream=True, tools=tools)
        started = time.monotonic()
        collected: list[str] = []
        final: dict[str, Any] = {}

        flight = _in_flight(self.base_url, self.model)
        waiting = flight.__enter__()
        try:
            for chunk in self._stream_transport(
                f"{self.base_url}/api/chat", payload, self.timeout
            ):
                waiting["answering"] = True
                fragment = (chunk.get("message") or {}).get("content", "")
                if fragment:
                    collected.append(fragment)
                    yield fragment
                # Tool calls arrive in the message alongside content, and on
                # some chunks instead of it. Kept from whichever chunk carries
                # them rather than assumed to be on the last one.
                if (chunk.get("message") or {}).get("tool_calls"):
                    final["message"] = chunk["message"]
                if chunk.get("done"):
                    # The final chunk carries the same counters as a unary
                    # response, and now they have somewhere to go.
                    _log_stream_stats(self.model, chunk)
                    final = {**chunk, **final}
                    break
        except TimeoutError as exc:
            raise BrainTimeoutError(
                f"{self.model} did not respond within {self.timeout}s"
            ) from exc
        except urllib.error.HTTPError as exc:
            detail = _read_error(exc)
            if exc.code == 404:
                raise ModelNotFoundError(
                    f"Ollama has no model {self.model!r}. "
                    f"Pull it with: ollama pull {self.model}"
                ) from exc
            raise BrainError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise AdapterUnavailableError(
                f"cannot reach Ollama at {self.base_url}: {exc.reason}"
            ) from exc
        finally:
            flight.__exit__(None, None, None)

        elapsed = time.monotonic() - started
        eval_ns = final.get("eval_duration")
        prompt_ns = final.get("prompt_eval_duration")
        return Completion(
            # Reassembled from what was yielded, so the return value and the
            # stream can never disagree about what the model said.
            text="".join(collected),
            model=final.get("model", self.model),
            tokens=final.get("eval_count"),
            duration_s=eval_ns / 1e9 if eval_ns else elapsed,
            prompt_tokens=final.get("prompt_eval_count"),
            prompt_duration_s=prompt_ns / 1e9 if prompt_ns else None,
            tool_calls=_parse_tool_calls(final),
            raw=final,
        )

    def _post_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        """POST /api/chat, dropping `think` if this backend rejects it.

        Not every model supports a thinking toggle. Rather than make the user
        discover that through a stack trace, notice it once and carry on
        without the field.
        """
        try:
            return self._transport(f"{self.base_url}/api/chat", payload, self.timeout)
        except urllib.error.HTTPError as exc:
            if "think" not in payload or exc.code not in (400, 422):
                raise
            detail = _read_error(exc)
            if "think" not in detail.lower():
                raise
            log.warning(
                "%s does not support a thinking toggle; continuing without it",
                self.model,
            )
            self._think_supported = False
            payload.pop("think", None)
            return self._transport(f"{self.base_url}/api/chat", payload, self.timeout)

    def warm(self) -> bool:
        """Load the model into VRAM without generating anything.

        Ollama loads on demand, so the first question after a restart pays the
        full load cost - about 7 s here, measured. This is the documented way
        to pay it deliberately: `/api/chat` with no messages
        loads the model and returns.

        Never raises. A failed preload is a slow first answer, not a broken
        Kai, and it must not be able to stop the backend from starting. It also
        means an Ollama version that declines the empty-messages form degrades
        to the old behaviour rather than crashing at boot.
        """
        payload: dict[str, Any] = {"model": self.model, "messages": []}
        if self.keep_alive is not None:
            payload["keep_alive"] = _keep_alive(self.keep_alive)
        if self.options:
            # Load with the window Kai will actually use. Ollama reloads the
            # model when num_ctx changes, so preloading at a different size
            # would pay the load cost twice and leave the second one in the
            # user's first request anyway.
            payload["options"] = dict(self.options)

        started = time.monotonic()
        try:
            self._transport(f"{self.base_url}/api/chat", payload, self.timeout)
        except Exception as exc:
            log.warning("could not preload %s: %s", self.model, exc)
            return False
        log.info(
            "preloaded %s in %.1fs; resident for %s",
            self.model,
            time.monotonic() - started,
            self.keep_alive or "the server's default",
        )
        return True

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Turn text into vectors, using the embedding model.

        A different model from the one that answers questions, and a small one
        - a few hundred megabytes beside the chat model's 9.5 GB. It gets the
        same `keep_alive`, because a model that is evicted between questions
        would pay a load cost on a path the user is waiting on.

        Batched in one request: Ollama accepts a list and returns a vector per
        input, which is one round trip instead of one per memory. That matters
        when backfilling a database written before embeddings existed.
        """
        if not self.embed_model:
            raise BrainError("no embedding model configured; set KAI_BRAIN_EMBED_MODEL")
        if not texts:
            return []

        payload: dict[str, Any] = {
            "model": self.embed_model,
            "input": list(texts),
        }
        if self.keep_alive is not None:
            payload["keep_alive"] = _keep_alive(self.keep_alive)

        try:
            body = self._transport(f"{self.base_url}/api/embed", payload, self.timeout)
        except TimeoutError as exc:
            raise BrainTimeoutError(
                f"{self.embed_model} did not respond within {self.timeout}s"
            ) from exc
        except urllib.error.HTTPError as exc:
            detail = _read_error(exc)
            if exc.code == 404:
                raise ModelNotFoundError(
                    f"Ollama has no model {self.embed_model!r}. "
                    f"Pull it with: ollama pull {self.embed_model}"
                ) from exc
            raise BrainError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise AdapterUnavailableError(
                f"cannot reach Ollama at {self.base_url}: {exc.reason}"
            ) from exc

        vectors = _parse_embeddings(body)
        if len(vectors) != len(texts):
            raise BrainError(
                f"asked {self.embed_model} for {len(texts)} vectors, got {len(vectors)}"
            )
        return vectors

    def available(self) -> bool:
        try:
            self._transport(f"{self.base_url}/api/version", None, 5.0)
        except Exception:
            return False
        return True

    def list_models(self) -> list[str]:
        try:
            body = self._transport(f"{self.base_url}/api/tags", None, 10.0)
        except Exception as exc:
            raise AdapterUnavailableError(
                f"cannot list models at {self.base_url}: {exc}"
            ) from exc
        return [m["name"] for m in body.get("models", [])]


def _parse_embeddings(body: dict[str, Any]) -> list[list[float]]:
    """Read vectors out of an embed response.

    `/api/embed` returns `embeddings`, a list of vectors. The older
    `/api/embeddings` returned `embedding`, a single one - accepted here
    because the cost of tolerating it is three lines, and the cost of not
    doing is a confusing failure against an older server.
    """
    raw = body.get("embeddings")
    if raw is None and isinstance(body.get("embedding"), list):
        raw = [body["embedding"]]
    if not isinstance(raw, list):
        raise BrainError(f"embed response had no vectors: {str(body)[:200]}")
    return [[float(value) for value in vector] for vector in raw]


def _log_stream_stats(model: str, chunk: dict[str, Any]) -> None:
    """Record generation speed from a stream's final chunk."""
    tokens = chunk.get("eval_count")
    eval_ns = chunk.get("eval_duration")
    if not tokens or not eval_ns:
        return
    duration = eval_ns / 1e9
    prompt_ns = chunk.get("prompt_eval_duration")
    log.info(
        "ollama stream: model=%s tokens=%s prompt_tokens=%s prompt_eval=%s "
        "(%.1f tok/s)",
        model,
        tokens,
        chunk.get("prompt_eval_count"),
        f"{prompt_ns / 1e9:.2f}s" if prompt_ns else "n/a",
        tokens / duration,
    )


def _parse_tool_calls(body: dict[str, Any]) -> tuple[ToolCall, ...]:
    """Extract tool requests from a response.

    Defensive on purpose: this is model output, so anything malformed is
    dropped rather than trusted. A tool call without a usable name is not a
    tool call.
    """
    raw = (body.get("message") or {}).get("tool_calls") or []
    calls: list[ToolCall] = []
    for entry in raw:
        function = (entry or {}).get("function") or {}
        name = function.get("name")
        if not isinstance(name, str) or not name:
            continue
        arguments = function.get("arguments")
        if not isinstance(arguments, dict):
            arguments = {}
        calls.append(ToolCall(name=name, arguments=arguments))
    return tuple(calls)


def _read_error(exc: urllib.error.HTTPError) -> str:
    """Best available description of an HTTP failure.

    The body is preferred because Ollama puts the useful message there, but it
    can be empty or already consumed - fall back to the reason rather than
    returning an empty string and losing the explanation entirely.
    """
    try:
        body = exc.read().decode("utf-8", "replace").strip()
    except Exception:  # pragma: no cover - defensive
        body = ""
    return (body or exc.reason or "unknown error")[:200]
