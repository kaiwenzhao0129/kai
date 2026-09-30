"""A turn that uses a tool is two generations, and the model opens each with a
mood marker. Both are stripped (2026-09-30: the second one reached the page)."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain


class _TwoGenerations:
    """An interface whose turn is: a marker, a tool call, then the answer."""

    default_system = "SYS"

    def stream_events(self, question, *, on_select=None):
        yield ("text", "<happy> ")
        yield ("tool", {"tool": "domain_status", "arguments": {}})
        yield ("text", "<rel")
        yield ("text", "axed> Everything is up.")
        return SimpleNamespace(
            pending=None, executed=[], proposed_plan=None, stopped=None
        )


def test_the_marker_after_a_tool_call_is_stripped_too(
    config, adapter, memory, tools, personality, planner, speech, diary
) -> None:
    app = create_app(
        config=replace(config, backend=replace(config.backend, mood=True)),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    )
    with TestClient(app) as client:
        client.app.state.interface = _TwoGenerations()
        body = client.post("/chat/stream", json={"prompt": "are my sites up?"}).text
        device = client.get("/device").json()
    text = ""
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n") if ": " in line)
        if lines.get("event") == "token":
            text += json.loads(lines["data"])["text"]
    assert text.strip() == "Everything is up."
    assert device["emotion"] == "relaxed"  # the face follows the last marker
