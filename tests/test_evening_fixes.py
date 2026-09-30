"""What the owner's evening test run found (2026-09-30)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from kai.backend import nightly
from kai.backend.mood import Stripper
from kai.backend.routes.chat import NO_TOOLS, WITH_TOOLS


def _stream(fragments: list[str]) -> str:
    stripper = Stripper()
    return "".join(stripper.feed(f) for f in fragments) + stripper.flush()


def test_a_reply_never_starts_with_blank_lines() -> None:
    assert _stream(["<relaxed>", "  ", "\n", "Okay, so."]) == "Okay, so."
    assert _stream(["   \n", "Oh, now that."]) == "Oh, now that."


def test_inner_spacing_is_kept() -> None:
    assert _stream(["<happy> One.", "\n\nTwo."]) == "One.\n\nTwo."


def test_memory_is_filed_with_the_loaded_uncensored_model(config, monkeypatch) -> None:
    config = replace(config, brain=replace(config.brain, adult_model="uncensored"))
    asked: list[str] = []

    def for_model(model, generation=None):
        asked.append(model)
        return "UNCENSORED"

    brains = SimpleNamespace(generation=config.brain.generation, for_model=for_model)
    monkeypatch.setattr(nightly, "chat_model_displaced", lambda c: True)
    chosen = nightly.distilling_brain(config, "EVERYDAY", "IFACE", brains)
    assert chosen == ("UNCENSORED", None)
    assert asked == ["uncensored"]

    monkeypatch.setattr(nightly, "chat_model_displaced", lambda c: False)
    chosen = nightly.distilling_brain(config, "EVERYDAY", "IFACE", brains)
    assert chosen == ("EVERYDAY", "IFACE")


def test_she_is_told_when_she_cannot_look_things_up() -> None:
    assert "calendar" in NO_TOOLS
    assert "Never describe what you would have found" in NO_TOOLS
    assert "never make up" in WITH_TOOLS


def test_the_page_marks_the_uncensored_switch_when_it_is_on(client) -> None:
    assert "#adult-row:has(input:checked)" in client.get("/").text
