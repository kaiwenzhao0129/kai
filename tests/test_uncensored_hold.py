"""Background jobs wait while the owner is in an uncensored conversation, and
the uncensored model is never reloaded at the wrong size (2026-10-01)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from kai.backend import actions, adult, nightly
from kai.config import GenerationConfig


def _context(config):
    return SimpleNamespace(need=lambda name: config, parts={})


def test_activity_is_recent_for_a_while_then_not() -> None:
    activity = adult._Activity()
    assert not activity.recent(now=100.0)
    activity.mark(now=100.0)
    assert activity.recent(now=100.0 + adult.HOLD_SECONDS - 1)
    assert not activity.recent(now=100.0 + adult.HOLD_SECONDS + 1)


def test_a_guarded_job_waits_mid_conversation(monkeypatch) -> None:
    ran = []
    job = actions._not_mid_uncensored(lambda a, c: ran.append(1) or "done")
    monkeypatch.setattr(nightly, "chat_model_displaced", lambda c: True)
    monkeypatch.setattr(adult, "ACTIVITY", SimpleNamespace(recent=lambda: True))
    assert job({}, _context(None)).startswith("not now")
    assert ran == []


def test_a_guarded_job_runs_once_the_conversation_is_over(monkeypatch) -> None:
    job = actions._not_mid_uncensored(lambda a, c: "done")
    monkeypatch.setattr(nightly, "chat_model_displaced", lambda c: True)
    monkeypatch.setattr(adult, "ACTIVITY", SimpleNamespace(recent=lambda: False))
    assert job({}, _context(None)) == "done"


def test_a_guarded_job_runs_when_the_everyday_model_is_loaded(monkeypatch) -> None:
    job = actions._not_mid_uncensored(lambda a, c: "done")
    monkeypatch.setattr(nightly, "chat_model_displaced", lambda c: False)
    monkeypatch.setattr(adult, "ACTIVITY", SimpleNamespace(recent=lambda: True))
    assert job({}, _context(None)) == "done"


def test_the_diary_and_the_advisor_are_guarded_and_the_rest_are_not() -> None:
    guarded = {
        name
        for name, action in actions.BUILTIN.items()
        if action.__code__.co_name == "guarded"
    }
    assert guarded == {"self_advice", "write_diary"}


def test_memory_reloads_the_uncensored_model_at_its_own_size(
    config, monkeypatch
) -> None:
    config = replace(config, brain=replace(config.brain, adult_model="roleplay"))
    asked = []
    brains = SimpleNamespace(
        generation=replace(GenerationConfig(), context_tokens=16384),
        for_model=lambda model, generation=None: asked.append(generation) or "B",
    )
    monkeypatch.setattr(nightly, "chat_model_displaced", lambda c: True)
    nightly.distilling_brain(config, "EVERYDAY", "IFACE", brains)
    assert asked[0].context_tokens == adult.ADULT_CONTEXT


def test_the_console_lists_the_checker(client) -> None:
    config = client.app.state.config
    if not config.brain.adult_model:
        client.app.state.config = replace(
            config,
            brain=replace(
                config.brain, adult_model="roleplay", adult_judge="small-judge"
            ),
        )
    routes = client.get("/nodes/compute").json()["routes"]
    assert routes["checker"]["model"] == "small-judge"
