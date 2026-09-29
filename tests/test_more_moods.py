"""`annoyed` and `concerned`: the feelings short of angry and sad (2026-09-29)."""

from __future__ import annotations

import pytest

from kai.backend import mood
from kai.backend.device import EMOTIONS
from kai.companion.models import VRM_PRESET


@pytest.mark.parametrize(
    ("feeling", "preset"), [("annoyed", "angry"), ("concerned", "sad")]
)
def test_a_new_feeling_is_heard_and_has_a_face(feeling: str, preset: str) -> None:
    assert feeling in EMOTIONS
    said, text = mood.split(f"<{feeling}>That bug again.")
    assert (said, text) == (feeling, "That bug again.")
    # A renderer that knows only VRM presets gets the nearest whole one.
    assert VRM_PRESET[feeling] == preset


def test_the_stream_holds_back_the_longer_markers() -> None:
    """`<concerned>` is eleven characters: split across fragments, none of it
    may leak into speech."""
    stripper = mood.Stripper()
    spoken = (
        stripper.feed("<conc") + stripper.feed("erned>Are you ok") + stripper.flush()
    )
    assert spoken == "Are you ok"
