"""Asking a node what it is and whether it is there.

One function per runtime, each returning the same `Probe` result, because the
registry must not care which kind of machine it is talking to. Adding a runtime
means adding a function here and a line in `PROBES`.

## Why the timeout is short and separate

`BrainConfig.timeout` defaults to 120 s, which is right for generation - a long
answer takes as long as it takes, and a cold model spends ~7 s loading before it
says anything at all. It is completely wrong for a health check. A probe exists
to answer "is this thing there", and a question that takes two minutes to answer
"no" is useless to a caller deciding where to send work. Two seconds is generous
for a listing endpoint on a machine that is actually up.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from kai.logging import get_logger
from kai.nodes.models import Model, Runtime

log = get_logger(__name__)

TIMEOUT_SECONDS = 2.0
DEGRADED_ABOVE_MS = 750.0
"""Answered, but too slowly to be a sensible destination.

Set against measured reality rather than taste: the runtime reaches the gaming
PC through a relay at 86-95 ms (`docs/network.md`), so this is not trying to
exclude it on latency. It is trying to catch a node that is swapping, thermally
throttled, or answering from a machine that is busy doing something else.
"""


def endpoint_label(base_url: str) -> str:
    """A useful endpoint identity without URL credentials or token-bearing parts."""
    try:
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
        if not parsed.scheme or not hostname:
            return "configured endpoint"
        host = f"[{hostname}]" if ":" in hostname else hostname
        port = f":{parsed.port}" if parsed.port is not None else ""
        return f"{parsed.scheme}://{host}{port}"
    except (TypeError, ValueError):
        return "configured endpoint"


@dataclass(frozen=True, slots=True)
class Probe:
    """What one health check found."""

    ok: bool
    models: tuple[Model, ...] = ()
    latency_ms: float | None = None
    error: str | None = None


def _get_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _normalise_lmstudio(kind: str | None) -> tuple[str, ...]:
    """LM Studio says `llm` / `embeddings` / `vlm`; Ollama says what it can do.

    Mapping the coarser vocabulary onto the finer one loses nothing that was
    there, and means the registry never branches on which runtime answered.
    """
    match kind:
        case "embeddings":
            return ("embedding",)
        case "vlm":
            return ("completion", "vision")
        case "llm":
            return ("completion",)
        case _:
            return ()


def _resident_ollama(
    root: str, timeout: float
) -> dict[str, tuple[int, int | None]] | None:
    """What is in VRAM right now and how much of it each takes, `GET /api/ps`.

    `None` means the question could not be asked, which is not the same as "none
    are" - `Model.loaded` keeps that distinction and the router sorts on it.

    A second round trip per probe, taken deliberately. `/api/tags` says what is
    *installed*; only `/api/ps` says what is *loaded*, and the difference is
    worth 7.7 s at the moment somebody routes to the wrong machine. On a LAN the
    extra call costs about 2 ms.

    `size_vram` comes back per model and is the only VRAM number either runtime
    reports. There is no capacity figure anywhere, which is why Module 12 ranks
    on what a load would *displace* rather than on what is free.
    """
    try:
        payload = _get_json(f"{root}/api/ps", timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        # Never fatal. A node that lists its models is up, whatever `/api/ps`
        # did - turning "I could not tell what is loaded" into "this node is
        # down" would be a health check inventing an outage.
        log.debug("%s did not answer /api/ps; residency unknown", endpoint_label(root))
        return None
    # (VRAM held, context the runner was loaded with). The second is what a
    # caller must ask for to use the model without Ollama reloading it.
    return {
        entry.get("name", ""): (
            entry.get("size_vram") or 0,
            entry.get("context_length"),
        )
        for entry in (payload.get("models") or ())
    }


def loaded_models(
    runtime: Runtime, base_url: str, timeout: float = 1.5
) -> list[dict[str, Any]] | None:
    """What a node holds in memory this second, and how much of each is on the
    GPU. Not cached: the console's compute strip asks every few seconds, and a
    registry refreshed every few minutes cannot show a model loading.

    `None` when it cannot be told - an LM Studio node, or no answer in time."""
    if runtime is not Runtime.OLLAMA:
        return None
    try:
        payload = _get_json(f"{base_url.rstrip('/')}/api/ps", timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    return [
        {
            "name": entry.get("name", ""),
            "size_bytes": entry.get("size") or 0,
            "vram_bytes": entry.get("size_vram") or 0,
            "context_tokens": entry.get("context_length"),
        }
        for entry in (payload.get("models") or ())
    ]


def probe_ollama(base_url: str, timeout: float = TIMEOUT_SECONDS) -> Probe:
    """`GET /api/tags` for what is installed, `GET /api/ps` for what is loaded."""
    root = base_url.rstrip("/")
    started = time.monotonic()
    try:
        payload = _get_json(f"{root}/api/tags", timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return Probe(ok=False, error=_reason(exc))

    # Latency is measured on the listing call alone, so the number keeps meaning
    # the same thing it did before residency was asked about.
    latency = (time.monotonic() - started) * 1000
    resident = _resident_ollama(root, timeout)
    models = tuple(
        Model(
            name=entry.get("name", "?"),
            capabilities=tuple(entry.get("capabilities", ())),
            context_tokens=(entry.get("details") or {}).get("context_length"),
            size_bytes=entry.get("size"),
            loaded=None if resident is None else entry.get("name", "?") in resident,
            vram_bytes=(resident or {}).get(entry.get("name", "?"), (None, None))[0],
            loaded_context=(resident or {}).get(entry.get("name", "?"), (None, None))[
                1
            ],
        )
        for entry in payload.get("models", ())
    )
    return Probe(ok=True, models=models, latency_ms=latency)


def _loaded(state: Any) -> bool | None:
    """`None` when the runtime did not say, which is not the same as "no"."""
    return state == "loaded" if isinstance(state, str) else None


def probe_lm_studio(base_url: str, timeout: float = TIMEOUT_SECONDS) -> Probe:
    """`GET /api/v0/models`, falling back to the OpenAI-compatible listing.

    The native endpoint reports type, context length and whether the model is
    loaded; `/v1/models` reports an id and nothing else. Preferring the first
    and accepting the second means an older LM Studio still registers - as a
    node with models but no capabilities, which the registry treats as "did not
    say" rather than "cannot".
    """
    root = base_url.rstrip("/")
    started = time.monotonic()
    try:
        payload = _get_json(f"{root}/api/v0/models", timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        try:
            payload = _get_json(f"{root}/v1/models", timeout)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return Probe(ok=False, error=_reason(exc))

    latency = (time.monotonic() - started) * 1000
    models = tuple(
        Model(
            name=entry.get("id", "?"),
            capabilities=_normalise_lmstudio(entry.get("type")),
            context_tokens=entry.get("max_context_length"),
            loaded=_loaded(entry.get("state")),
        )
        for entry in payload.get("data", ())
    )
    return Probe(ok=True, models=models, latency_ms=latency)


PROBES = {
    Runtime.OLLAMA: probe_ollama,
    Runtime.LM_STUDIO: probe_lm_studio,
}


def probe(runtime: Runtime, base_url: str, timeout: float = TIMEOUT_SECONDS) -> Probe:
    """Health-check a node. Never raises: a probe that throws is a probe that
    turned "this node is down" into "the caller is down"."""
    checker = PROBES.get(runtime)
    if checker is None:  # pragma: no cover - Runtime is closed
        return Probe(ok=False, error=f"no probe for runtime {runtime!r}")
    try:
        return checker(base_url, timeout)
    except Exception as exc:  # noqa: BLE001 - see the docstring
        log.warning(
            "probe of %s failed (%s)", endpoint_label(base_url), type(exc).__name__
        )
        return Probe(ok=False, error=f"probe failed ({type(exc).__name__})")


def _reason(exc: Exception) -> str:
    """A short reason a person can act on, not a stack trace."""
    if isinstance(exc, TimeoutError):
        return "timed out"
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, urllib.error.URLError):
        return (
            "timed out"
            if isinstance(exc.reason, TimeoutError)
            else "connection refused"
            if isinstance(exc.reason, ConnectionRefusedError)
            else "unreachable"
        )
    if isinstance(exc, OSError):
        return "unreachable"
    if isinstance(exc, ValueError):
        return "invalid response"
    return f"request failed ({type(exc).__name__})"
