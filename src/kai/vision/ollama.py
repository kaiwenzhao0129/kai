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
import urllib.error
import urllib.request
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
    """Turns bytes into a description, using a model Ollama already has."""

    def __init__(
        self,
        model: str,
        base_url: str,
        timeout: float = TIMEOUT,
        keep_alive: str = KEEP_ALIVE,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.keep_alive = keep_alive

    def __call__(self, data: bytes, image_format: str, prompt: str) -> str:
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
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:200]
            if exc.code == 404:
                raise VisionError(
                    f"{self.model!r} is not pulled on this backend. "
                    f"`ollama pull {self.model}` on the host first."
                ) from exc
            raise VisionError(f"the vision backend refused: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # Unreachable, not unprocessable. `KAI_VISION_BASE_URL` may name
            # another machine entirely, and that machine may simply be asleep.
            raise VisionUnavailableError(
                f"cannot reach {self.base_url}: {exc}"
            ) from exc

        return str(body.get("message", {}).get("content", ""))
