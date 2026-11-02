"""Describing an image with a vision model served by Ollama.

Kept out of `brain/adapters/` deliberately. The brain's adapter turns
*conversations* into completions and carries a context budget, a keep-alive
policy and a tool schema; none of that applies to handing over one picture and
one question. Sharing the class would mean every vision call inheriting a
conversation's machinery, and every brain call carrying an `images` field that
is almost always empty.

What they do share is the wire format - Ollama takes base64 images on an
ordinary `/api/chat` message - so this is small on purpose.
"""

from __future__ import annotations

import base64
import json
import queue
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any

from kai.errors import VisionError, VisionUnavailableError
from kai.logging import get_logger

log = get_logger(__name__)

TIMEOUT = 180.0
"""Longer than the brain's default, and for a reason it does not share: a
vision model is usually not the resident one, so a first call pays a model swap
before it looks at anything."""

KEEP_ALIVE = "5m"
"""How long the vision model stays loaded after a call.

This was `0` - unload immediately - on the reasoning that "a vision model held
in VRAM is the chat model evicted". That reasoning is backwards. **`keep_alive`
does not prevent an eviction; the eviction happens when the vision model
loads.** All this controls is whether it lingers afterwards, by which point the
chat model has already gone if it was going to.

What `0` actually bought was a reload on every single call. Measured against
`moondream` on the host:

    keep_alive=0    4.2s per call, 3.1s of it loading
    keep_alive=5m   0.1s per call, 0.0s of it loading

- and `qwen3:14b` stayed resident throughout, because 9.3 GB and 1.1 GB fit in
12 together. A small vision model coexists, and unloading it after every call
paid three seconds for nothing.

Five minutes rather than `-1`: a large vision model *does* displace the chat
model, and holding one indefinitely for a question somebody asked once is the
opposite mistake. Set `KAI_VISION_KEEP_ALIVE=0` to get the old behaviour on a
card too small to hold both.
"""


class OllamaVision:
    """Single-flight async worker queue for Ollama vision requests.

    `submit()` is non-blocking and reports the time spent waiting in the queue.
    The callable interface stays synchronous for existing HTTP routes.
    """

    def __init__(
        self,
        model: str,
        base_url: str,
        timeout: float = TIMEOUT,
        keep_alive: str = KEEP_ALIVE,
        fallback_base_url: str = "",
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.fallback_base_url = fallback_base_url.rstrip("/")
        self.active_base_url = self.base_url
        self.timeout = timeout
        self.keep_alive = keep_alive
        self._jobs: queue.Queue[_VisionJob] = queue.Queue(maxsize=2)
        self._worker: threading.Thread | None = None
        self._worker_lock = threading.Lock()
        self._thread_state = threading.local()

    @property
    def last_queue_latency_ms(self) -> float | None:
        return getattr(self._thread_state, "queue_latency_ms", None)

    def submit(
        self, data: bytes, image_format: str, prompt: str
    ) -> Future[QueuedVisionResult]:
        future: Future[QueuedVisionResult] = Future()
        self._ensure_worker()
        try:
            self._jobs.put_nowait(
                _VisionJob(data, image_format, prompt, time.monotonic(), future)
            )
        except queue.Full as exc:
            raise VisionUnavailableError("vision queue is full; retry shortly") from exc
        return future

    def _ensure_worker(self) -> None:
        with self._worker_lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._work, name="kai-ollama-vision", daemon=True
                )
                self._worker.start()

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            try:
                if not job.future.set_running_or_notify_cancel():
                    continue
                started = time.monotonic()
                queue_ms = max(0.0, (started - job.queued_at) * 1000)
                try:
                    text = self._describe_sync(job.data, job.image_format, job.prompt)
                    job.future.set_result(
                        QueuedVisionResult(
                            text=text,
                            queue_latency_ms=queue_ms,
                            duration_ms=(time.monotonic() - started) * 1000,
                        )
                    )
                except Exception as exc:
                    job.future.set_exception(exc)
            finally:
                self._jobs.task_done()

    def __call__(self, data: bytes, image_format: str, prompt: str) -> str:
        future = self.submit(data, image_format, prompt)
        try:
            result = future.result(timeout=self.timeout * 2 + 5)
        except FutureTimeout as exc:
            future.cancel()
            raise VisionUnavailableError(
                "vision request timed out in the worker queue"
            ) from exc
        self._thread_state.queue_latency_ms = result.queue_latency_ms
        return result.text

    def _describe_sync(self, data: bytes, image_format: str, prompt: str) -> str:
        """The `Describer` signature. `image_format` is unused by Ollama, which
        sniffs the bytes itself - it is in the signature because another backend
        will want it."""
        payload: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64.b64encode(data).decode("ascii")],
                }
            ],
            "keep_alive": self.keep_alive,
        }
        body = None
        failures = []
        bases = [self.base_url]
        if self.fallback_base_url and self.fallback_base_url != self.base_url:
            bases.append(self.fallback_base_url)
        for base in bases:
            if len(bases) > 1:
                # A separate short probe prevents a black-holed direct link
                # from consuming the long model-generation timeout before the
                # Tailscale fallback is attempted.
                try:
                    with urllib.request.urlopen(
                        f"{base}/api/tags", timeout=min(2.0, self.timeout)
                    ):
                        pass
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    failures.append(f"{base}: {exc}")
                    continue
            request = urllib.request.Request(
                f"{base}/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = json.loads(response.read().decode("utf-8"))
                self.active_base_url = base
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:200]
                if exc.code == 404:
                    raise VisionError(
                        f"{self.model!r} is not pulled on this backend. "
                        f"`ollama pull {self.model}` on the host first."
                    ) from exc
                raise VisionError(f"the vision backend refused: {detail}") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                failures.append(f"{base}: {exc}")
        if body is None:
            raise VisionUnavailableError(
                "cannot reach vision backend(s): " + "; ".join(failures)
            )

        return str(body.get("message", {}).get("content", ""))


@dataclass(frozen=True, slots=True)
class QueuedVisionResult:
    text: str
    queue_latency_ms: float
    duration_ms: float


@dataclass(frozen=True, slots=True)
class _VisionJob:
    data: bytes
    image_format: str
    prompt: str
    queued_at: float
    future: Future[QueuedVisionResult]
