"""Vision - Kai understands images.

**This module must not contain** decision making, memory, or actions. It turns
an image into a description and returns it. What that description means, and
whether anything should happen because of it, belongs to whoever asked.

The model arrives as a `Describer` callable, exactly as memory takes a
summariser and the diary takes a writer. This module never learns that Ollama
exists, which is what keeps the vision model replaceable - the spec asks for
that in as many words.

## Images are not kept

The bytes are read, described, and dropped. What survives is the description and
a 16-character content hash.

That is the whole of "respect privacy" as this module reads it. A vision system
that retains every image it is shown is a surveillance archive with a helpful
interface, and the retention is the part nobody notices until it matters. The
hash is enough to see that the same picture was described twice; it is not
enough to reconstruct it.

If a caller wants the image kept, the caller keeps it. `source` records where it
came from so a description can say what it was looking at.

## What it costs on this hardware

A vision model and `qwen3:14b` do not fit in 12 GB together, so describing an
image evicts the chat model and answering the next question loads it back.
Measured at ~7 s each way (`docs/brain.md`), which is a real cost and not a
prohibitive one - the original deferral assumed ~50 s, and that number was
wrong. Kai does not make that trade silently: nothing here runs unless somebody
sends an image.

Specification: `specs/08-vision.md`
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from datetime import UTC, datetime
from pathlib import Path

from kai.errors import VisionError, VisionUnsupportedError
from kai.logging import get_logger
from kai.vision.models import (
    FORMATS,
    MAX_BYTES,
    Description,
    Detail,
    Image,
    digest,
    sniff,
)

__all__ = [
    "Vision",
    "Image",
    "Description",
    "Detail",
    "Describer",
    "NAME",
    "SPEC",
]

NAME = "vision"
SPEC = "specs/08-vision.md"

log = get_logger(__name__)

Describer = Callable[[bytes, str, str], str]
"""Takes the image bytes, its format, and a prompt; returns what it sees.

Supplied by the caller. The backend wires a vision-capable model in; this module
never learns which.
"""

PROMPTS: dict[Detail, str] = {
    Detail.BRIEF: ("Describe this image in one sentence. State only what is visible."),
    Detail.FULL: (
        "Describe this image: the subject, the setting, and any text that is "
        "legible. State only what is visible. If something is unclear, say so "
        "rather than guessing."
    ),
    Detail.TEXT: (
        "Transcribe every word visible in this image, verbatim and in reading "
        "order. Do not describe the image, do not summarise, and do not "
        "correct spelling. If a word is unreadable write [unreadable] rather "
        "than guessing what it probably says."
    ),
}
"""Each ends by telling the model what to do when it cannot tell.

A vision model asked to describe something will describe it whether or not it
can see it, and a confident wrong transcription of an invoice is worse than an
admission - which is why `TEXT` says so twice.
"""


class Vision:
    """Turns images into descriptions. Keeps neither."""

    def __init__(
        self,
        describer: Describer | None = None,
        model: str = "",
        max_bytes: int = MAX_BYTES,
    ) -> None:
        self._describe = describer
        self._model = model
        self._max_bytes = max_bytes

    @property
    def available(self) -> bool:
        """Whether anything can actually describe an image.

        False is the ordinary state: it means no vision-capable model is
        configured, which is a deployment choice rather than a fault.
        """
        return self._describe is not None

    @property
    def model(self) -> str:
        return self._model

    @property
    def active_endpoint(self) -> str | None:
        """The endpoint most recently used by the configured describer."""
        return getattr(self._describe, "active_base_url", None)

    # -- accepting ---------------------------------------------------------

    def accept(self, data: bytes, source: str = "") -> Image:
        """Check some bytes are an image this can handle, and wrap them.

        Separate from `describe` so a caller can validate an upload before
        paying for a model swap.
        """
        if not data:
            raise VisionError("the image is empty")
        if len(data) > self._max_bytes:
            raise VisionError(
                f"the image is {len(data) / 1e6:.1f} MB; the limit is "
                f"{self._max_bytes / 1e6:.0f} MB"
            )

        # By content, not by filename. A caller controls the name.
        found = sniff(data)
        if found is None or found not in FORMATS:
            raise VisionUnsupportedError(
                f"not a supported image. Expected one of "
                f"{', '.join(sorted(FORMATS))}, and the bytes do not look like "
                "any of them."
            )
        return Image(data=data, format=found, digest=digest(data), source=source)

    def read(self, path: Path | str, allowed: Sequence[Path] = ()) -> Image:
        """Load an image from disk, inside the allowed paths if any are given.

        The confinement is the caller's - this module has no configuration and
        no opinion about which directories exist. Passing nothing means the
        caller has already decided, which is what the backend does after the
        tool manager has checked.
        """
        target = Path(path).expanduser().resolve()
        if allowed and not any(
            target.is_relative_to(Path(root).expanduser().resolve()) for root in allowed
        ):
            raise VisionError(f"{target} is outside the allowed paths")
        if not target.is_file():
            raise VisionError(f"no such image: {target}")
        return self.accept(target.read_bytes(), source=str(target))

    # -- describing --------------------------------------------------------

    def describe(
        self, image: Image, detail: Detail = Detail.FULL, prompt: str | None = None
    ) -> Description:
        """Ask the model what it sees.

        `prompt` overrides the built-in one for the chosen detail, which is how
        a caller asks a specific question - "which of these is the error?" -
        rather than getting a general description and reading it themselves.
        """
        if self._describe is None:
            raise VisionUnsupportedError(
                "no vision model is configured. Set KAI_VISION_MODEL to a "
                "model the backend serves, and note that it will evict the "
                "chat model from VRAM while it runs."
            )

        started = time.monotonic()
        try:
            text = self._describe(image.data, image.format, prompt or PROMPTS[detail])
        except VisionError:
            raise
        except Exception as exc:
            # A vision backend is somebody else's code reached over a socket.
            # Whatever it does wrong, it fails as a vision failure rather than
            # as an unhandled 500 in whatever asked.
            raise VisionError(f"the vision model failed: {exc}") from exc

        elapsed = (time.monotonic() - started) * 1000
        queue_latency = getattr(self._describe, "last_queue_latency_ms", None)
        duration = (
            max(0.0, elapsed - queue_latency) if queue_latency is not None else elapsed
        )
        cleaned = (text or "").strip()
        if not cleaned:
            raise VisionError("the vision model returned nothing")

        log.info(
            "described image %s (%s, %.1f KB) in %.0fms",
            image.digest,
            image.format,
            image.size / 1024,
            duration,
        )
        return Description(
            text=cleaned,
            digest=image.digest,
            detail=detail,
            model=self._model,
            at=datetime.now(UTC),
            source=image.source,
            duration_ms=duration,
            queue_latency_ms=queue_latency,
        )

    def submit(
        self,
        data: bytes,
        *,
        detail: Detail = Detail.FULL,
        source: str = "",
        prompt: str | None = None,
    ) -> Future[Description]:
        """Queue a description and return immediately to the camera monitor."""
        image = self.accept(data, source=source)
        output: Future[Description] = Future()
        if self._describe is None:
            output.set_exception(
                VisionUnsupportedError(
                    "no vision model is configured. Set KAI_VISION_MODEL to a "
                    "model the backend serves."
                )
            )
            return output
        submit = getattr(self._describe, "submit", None)
        if not callable(submit):

            def run() -> None:
                try:
                    output.set_result(self.describe(image, detail, prompt))
                except Exception as exc:
                    output.set_exception(exc)

            threading.Thread(target=run, name="kai-vision-submit", daemon=True).start()
            return output

        queued = submit(image.data, image.format, prompt or PROMPTS[detail])

        def complete(done: Future) -> None:
            if output.cancelled():
                return
            try:
                result = done.result()
                cleaned = (result.text or "").strip()
                if not cleaned:
                    raise VisionError("the vision model returned nothing")
                output.set_result(
                    Description(
                        text=cleaned,
                        digest=image.digest,
                        detail=detail,
                        model=self._model,
                        at=datetime.now(UTC),
                        source=image.source,
                        duration_ms=result.duration_ms,
                        queue_latency_ms=result.queue_latency_ms,
                    )
                )
            except Exception as exc:
                output.set_exception(exc)

        queued.add_done_callback(complete)
        output.add_done_callback(
            lambda done: queued.cancel() if done.cancelled() else None
        )
        return output

    def look(
        self,
        data: bytes,
        *,
        detail: Detail = Detail.FULL,
        source: str = "",
        prompt: str | None = None,
    ) -> Description:
        """Accept and describe in one call. The common case."""
        return self.describe(self.accept(data, source=source), detail, prompt)
