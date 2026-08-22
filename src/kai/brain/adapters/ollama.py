"""Ollama backend, over its HTTP API.

Uses `urllib` from the standard library rather than `requests` or `httpx`. The
whole surface used here is one POST and one GET of JSON; adding an HTTP library
for that would be the first runtime dependency in the project, and it would not
earn its place.

The transport is injectable so tests exercise this adapter without a server.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from kai.brain.messages import Completion, Message, ToolCall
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


class OllamaAdapter:
    """Talks to an Ollama server.

    Note on model loading: on a machine where the GPU sits behind a narrow PCIe
    link, the first request after the model is evicted pays a large load cost
    (about 50 s for a 9.5 GB model at PCIe x2). That is why `timeout` defaults
    generously and why the server should be configured to keep models resident.
    """

    name = "ollama"

    def __init__(
        self,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 120.0,
        think: bool | None = False,
        transport: Transport = _http_json,
        stream_transport: StreamTransport = _http_json_stream,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.think = think
        self._transport = transport
        self._stream_transport = stream_transport
        # Flipped permanently if the server rejects the field, so the retry
        # below happens at most once per adapter rather than every call.
        self._think_supported = True

    def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]] = (),
    ) -> Completion:
        if not messages:
            raise BrainError("cannot complete an empty message list")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.as_dict() for m in messages],
            "stream": False,
        }
        if tools:
            payload["tools"] = list(tools)
        if self.think is not None and self._think_supported:
            payload["think"] = self.think
        started = time.monotonic()

        try:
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

        log.debug(
            "ollama completion: model=%s tokens=%s duration=%.2fs",
            self.model,
            tokens,
            duration,
        )
        return Completion(
            text=text,
            model=body.get("model", self.model),
            tokens=tokens,
            duration_s=duration,
            tool_calls=_parse_tool_calls(body),
            raw=body,
        )

    def stream(self, messages: Sequence[Message]) -> Iterator[str]:
        """Yield content fragments as Ollama produces them.

        Errors are translated exactly as in `complete()`. Note they can only be
        raised before the first fragment is yielded — once a caller has started
        consuming, a mid-stream failure surfaces as a truncated response, which
        is why the backend sends an explicit error event.
        """
        if not messages:
            raise BrainError("cannot stream an empty message list")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.as_dict() for m in messages],
            "stream": True,
        }
        if self.think is not None and self._think_supported:
            payload["think"] = self.think

        try:
            for chunk in self._stream_transport(
                f"{self.base_url}/api/chat", payload, self.timeout
            ):
                fragment = (chunk.get("message") or {}).get("content", "")
                if fragment:
                    yield fragment
                if chunk.get("done"):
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
