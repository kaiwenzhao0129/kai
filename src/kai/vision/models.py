"""Images on their way in, and descriptions on their way out."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

MAX_BYTES = 12 * 1024 * 1024
"""The largest image accepted.

A phone photograph is 2-5 MB and a screenshot is under one. Twelve is generous
for both and small enough that a caller sending a video frame-by-frame is
refused rather than accommodated.
"""

FORMATS: frozenset[str] = frozenset({"png", "jpeg", "jpg", "webp", "gif"})
"""What the model backends actually accept. Checked by *content*, not by the
filename - a caller controls the extension and does not control the bytes."""

MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)
"""Enough of each header to identify it. WebP is checked separately because its
marker is not at offset zero."""


class Detail(StrEnum):
    """How much the caller wants said."""

    BRIEF = "brief"
    """A sentence. What a notification or a log line needs."""

    FULL = "full"
    """A paragraph: subject, setting, anything legible."""

    TEXT = "text"
    """Only the words in the image, verbatim. The screenshot case, and the one
    where invention is most expensive - a misread digit in a transcribed
    invoice is worse than an admission that it was unreadable."""


def sniff(data: bytes) -> str | None:
    """The image format, from the bytes. `None` if it is not an image.

    By content rather than by name, because a caller supplies the filename and
    does not supply the file's first eight bytes. This is not a security
    boundary on its own - a decoder is what would be attacked - but claiming a
    format the file does not have should not be free.
    """
    for prefix, name in MAGIC:
        if data.startswith(prefix):
            return name
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def digest(data: bytes) -> str:
    """A short content hash, so a description can name its image without the
    image being kept. See the module docstring in `__init__`."""
    return hashlib.sha256(data).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class Image:
    """An image accepted for description. The bytes are not stored anywhere."""

    data: bytes
    format: str
    digest: str
    source: str = ""
    """Where it came from, in words - a path, or the name of an upload. For a
    person reading a description later, never for reopening the file."""

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass(frozen=True, slots=True)
class Description:
    """What a model said about an image.

    The image is gone by the time this exists. `digest` is what ties the two
    together, which is enough to notice that the same picture was described
    twice and not enough to reconstruct it.
    """

    text: str
    digest: str
    detail: Detail
    model: str
    at: datetime
    source: str = ""
    duration_ms: float | None = None
    queue_latency_ms: float | None = None
    tags: tuple[str, ...] = field(default_factory=tuple)
    """Coarse labels the caller asked for, if any. Never invented here - the
    model is asked, and what it says is recorded as its claim."""

    def summarise(self) -> str:
        where = f" ({self.source})" if self.source else ""
        return f"[image {self.digest}{where}] {self.text}"
