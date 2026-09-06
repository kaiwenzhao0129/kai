"""Module 28: showing Kai something, in one request.

There is nothing here about cameras, frames, detection or temporal context.
`specs/28-vision.md` records why: no camera exists on this host, the GPU has
about 1.7 GB free with the chat model resident, and describing frames nobody
asked about would break the sentence Module 8 ends its cost note with - *nothing
runs unless somebody sends an image*.

What is tested is the box that can be built: an image and a question in, an
answer out, with the question reaching the model that can actually see.
"""

from __future__ import annotations

import io
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.brain import Brain
from kai.brain.messages import ToolCall
from kai.vision.models import Description, Detail


class _Eyes:
    """A vision model that reports what it was asked."""

    def __init__(self, text: str = "a stack trace on a dark background") -> None:
        self.text = text
        self.available_ = True
        self.asked: list[str | None] = []

    @property
    def available(self) -> bool:
        return self.available_

    def accept(self, data: bytes, source: str = ""):
        return (data, source)

    def look(self, data, detail=Detail.FULL, source="", prompt=None) -> Description:
        # `/vision/describe` calls `look`, the chat path calls `accept` +
        # `describe`. The fake implements both because the real class does, and
        # a fake that implements less than the real class is how a correct call
        # turns into a test failure.
        return self.describe(self.accept(data, source), detail, prompt)

    def describe(self, image, detail=Detail.FULL, prompt=None) -> Description:
        self.asked.append(prompt)
        return Description(
            text=self.text,
            digest="0123456789abcdef",
            detail=detail,
            model="fake-eyes",
            at=datetime.now(UTC),
            source=image[1],
        )


@pytest.fixture
def eyes() -> _Eyes:
    return _Eyes()


@pytest.fixture
def looking(config, adapter, memory, personality, planner, diary, eyes, tmp_path):
    app = create_app(
        config=replace(
            config,
            tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
        vision=eyes,
    )
    with TestClient(app) as client:
        yield client


def _show(client, data: bytes = b"\x89PNG....", **fields):
    return client.post(
        "/chat/image",
        files={"image": ("shot.png", io.BytesIO(data), "image/png")},
        data={k: str(v) for k, v in fields.items()},
    )


# -- one round trip ----------------------------------------------------------


def test_an_image_and_a_question_are_answered(looking, adapter):
    body = _show(looking, prompt="which line is the error?").json()

    assert body["text"] == adapter.reply
    assert body["route"] is not None


def test_the_question_goes_to_the_model_that_can_see(looking, eyes):
    """A generic description followed by a chat model reasoning about that
    description loses exactly the detail the question was about. `Vision.describe`
    takes a prompt override for this reason, and this is the caller using it."""
    _show(looking, prompt="which line is the error?")

    assert eyes.asked == ["which line is the error?"]


def test_an_image_with_no_question_is_still_answered(looking, eyes):
    _show(looking)

    assert eyes.asked == [None]


def test_the_reply_says_what_kai_saw(looking, eyes):
    """A model that misread a screenshot and answered confidently is
    indistinguishable from one that read it correctly and is wrong, unless you
    can see what it thought it was looking at."""
    eyes.text = "a stack trace, NameError on line 12"
    body = _show(looking, prompt="what went wrong?").json()

    assert body["saw"]["text"] == "a stack trace, NameError on line 12"
    assert body["saw"]["digest"] == "0123456789abcdef"
    assert body["saw"]["model"] == "fake-eyes"


def test_what_was_seen_reaches_the_model_as_context(looking, adapter, eyes):
    """Context rather than the user's words: an observation is something Kai
    produced on the person's behalf, and the boundary matters for the same
    reason it does for tool output."""
    eyes.text = "a stack trace, NameError on line 12"
    _show(looking, prompt="what went wrong?")

    seen = [
        message.content
        for messages in adapter.seen
        for message in messages
        if "NameError on line 12" in (message.content or "")
    ]
    assert seen, "what Kai saw never reached the model"


# -- the same turn as any other ----------------------------------------------


def test_an_image_turn_is_recorded_in_its_conversation(looking, memory):
    conversation = looking.post("/memory/conversations").json()["id"]

    _show(looking, prompt="what is this?", conversation_id=conversation)

    roles = [turn.role for turn in memory.history(conversation, limit=10)]
    assert roles == ["user", "assistant"]


def test_a_plan_proposed_from_an_image_belongs_to_the_conversation(
    looking, adapter, planner
):
    adapter.reply = "1. Fix line 12"
    conversation = looking.post("/memory/conversations").json()["id"]
    adapter.tool_calls = (
        ToolCall(name="propose_plan", arguments={"goal": "fix the traceback"}),
    )

    body = _show(
        looking, prompt="help me fix this", conversation_id=conversation, use_tools=True
    ).json()

    assert planner.get(body["proposed_plan"]["plan_id"]).conversation_id == conversation


# -- refusing clearly --------------------------------------------------------


def test_a_host_that_cannot_see_says_so(
    config, adapter, memory, personality, planner, diary, eyes
):
    """`KAI_VISION_*` is unset on this host, so this is the default deployment
    rather than an edge case. It must keep serving text."""
    eyes.available_ = False
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        personality=personality,
        planner=planner,
        diary=diary,
        vision=eyes,
    )
    with TestClient(app) as client:
        response = _show(client, prompt="what is this?")
        assert response.status_code == 501
        assert "text" in response.json()["detail"].lower()

        assert client.post("/chat", json={"prompt": "hello"}).status_code == 200


# -- what did not change -----------------------------------------------------


def test_describe_still_returns_only_a_description(looking, eyes):
    """A caller that wants the words and no conversation should not be forced
    through one."""
    response = looking.post(
        "/vision/describe",
        json={"image": "iVBORw0KGgo=", "source": "shot.png"},
    )

    assert response.status_code == 200
    assert "route" not in response.json()
