"""Shared fixtures.

The backend is always tested against a fake brain: no model, no network, no
GPU. That keeps the suite fast and deterministic, and proves the backend really
is decoupled from the brain rather than merely claiming to be.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.brain.messages import Completion, Message
from kai.config import load_config
from kai.diary import Diary
from kai.memory import Memory
from kai.personality import Personality, Profile
from kai.planner import Planner
from kai.speech import NullTranscriber, Speech
from kai.tools import build_manager


class FakeAdapter:
    """Records what it was asked, returns what it was told to."""

    name = "fake"

    def __init__(self, reply: str = "a reply", raises: Exception | None = None):
        self.model = "fake-model"
        self.reply = reply
        self.raises = raises
        self.seen: list[Sequence[Message]] = []
        self.tools_offered: list[dict] = []
        self.tool_calls: tuple = ()
        self.is_available = True
        self.prompt_tokens: int | None = None
        """What the backend claims the prompt cost, for tests that check the
        brain's estimate against it."""

    def complete(
        self, messages: Sequence[Message], tools: Sequence[dict] = ()
    ) -> Completion:
        self.seen.append(list(messages))
        self.tools_offered = list(tools)
        if self.raises is not None:
            raise self.raises
        calls, self.tool_calls = self.tool_calls, ()
        return Completion(
            text="" if calls else self.reply,
            model=self.model,
            tokens=7,
            duration_s=0.5,
            prompt_tokens=self.prompt_tokens,
            tool_calls=calls,
            raw={},
        )

    def available(self) -> bool:
        return self.is_available

    def list_models(self) -> list[str]:
        return [self.model]


@pytest.fixture
def adapter() -> FakeAdapter:
    return FakeAdapter()


@pytest.fixture
def config(tmp_path_factory):
    """A config whose state lives in a temporary directory.

    Without `KAI_DATA_DIR` the default is `./data` inside the repository, so any
    test building an app without injecting every store wrote to the developer's
    real database - accumulating tasks, runs and memories across runs, and
    letting one test see another's leftovers. Harmless while nothing scheduled
    ran; not harmless once something did.
    """
    return load_config(
        environ={
            "KAI_BRAIN_PROVIDER": "echo",
            "KAI_DATA_DIR": str(tmp_path_factory.mktemp("kai-data")),
            # No background worker in the test process. A scheduler thread
            # firing whatever happens to be due races with whatever the test is
            # asserting, and the failure lands somewhere else entirely - a
            # prompt-injection test in another file, on CI, sometimes. Tests
            # that want a tick call one.
            "KAI_TASKS_ENABLED": "false",
        }
    )


@pytest.fixture
def memory():
    """Ephemeral memory: no file, no leakage between tests."""
    store = Memory.in_memory()
    yield store
    store.close()


@pytest.fixture
def tools(config):
    """Tools disabled, matching the production default."""
    return build_manager(config)


@pytest.fixture
def enabled_tools(config, tmp_path):
    """Tools on, confined to a temporary directory."""
    from dataclasses import replace

    return build_manager(replace(config.tools, enabled=True, allowed_paths=(tmp_path,)))


@pytest.fixture
def personality():
    """A fixed personality so prompt assertions are deterministic."""
    return Personality(Profile(name="Kai", custom_instructions="SYS"))


@pytest.fixture
def planner():
    store = Planner.in_memory()
    yield store
    store.close()


@pytest.fixture
def diary():
    """Ephemeral diary: no file, and no nightly thread.

    The backend only starts the writer when it built the brain itself, so a
    test that injects a fake brain never gets a background thread - which is
    what keeps the suite deterministic."""
    store = Diary.in_memory()
    yield store
    store.close()


@pytest.fixture
def speech():
    """Speech deliberately absent.

    Injected rather than inherited: whether faster-whisper happens to be
    installed on the machine running the tests must not change the result.
    Tests that want a working backend supply their own.
    """
    return Speech(NullTranscriber())


@pytest.fixture
def client(config, adapter, memory, tools, personality, planner, speech, diary):
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    )
    with TestClient(app) as test_client:
        yield test_client
