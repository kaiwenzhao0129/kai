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
from collections.abc import Callable, Sequence
from typing import Any

from kai.brain.messages import Completion, Message
from kai.errors import (
    AdapterUnavailableError,
    BrainError,
    BrainTimeoutError,
    ModelNotFoundError,
)
from kai.logging import get_logger

log = get_logger(__name__)

Transport = Callable[[str, dict[str, Any] | None, float], dict[str, Any]]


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
        transport: Transport = _http_json,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport

    def complete(self, messages: Sequence[Message]) -> Completion:
        if not messages:
            raise BrainError("cannot complete an empty message list")

        payload = {
            "model": self.model,
            "messages": [m.as_dict() for m in messages],
            "stream": False,
        }
        started = time.monotonic()

        try:
            body = self._transport(f"{self.base_url}/api/chat", payload, self.timeout)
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
            raw=body,
        )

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


def _read_error(exc: urllib.error.HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", "replace")[:200]
    except Exception:  # pragma: no cover - defensive
        return exc.reason or "unknown error"
