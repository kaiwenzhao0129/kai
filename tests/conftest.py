"""Shared fixtures.

The backend is always tested against a fake brain: no model, no network, no
GPU. That keeps the suite fast and deterministic, and proves the backend really
is decoupled from the brain rather than merely claiming to be.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai import config as config_module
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


@pytest.fixture(autouse=True)
def _no_real_env_file(monkeypatch) -> None:
    """No test reads a real `.env` - not a developer's, not a deployed host's.

    Autouse and unconditional, because the failure it prevents is invisible
    until it is expensive. `load_config(environ={...})` looks isolated and is
    not: it merges whatever `.env` sits next to the source underneath the
    mapping you passed. Fifty-two call sites in this suite relied on that file
    being absent or boring.

    It stopped being boring the day a host had `KAI_OUTBOUND_CHANNELS` set. Two
    tests asserting outbound is empty by default failed there and nowhere else,
    inside `deploy.sh` - which runs this suite as a deploy gate, so a
    *correctly configured* machine was the only kind that could not deploy. The
    tests were right about the code and wrong about the world.

    A path that cannot exist, rather than a `tmp_path`: this runs for every one
    of a thousand tests, and none of them needs a directory created to prove a
    file is missing. A test that genuinely wants file values passes `env_file=`
    explicitly, which still wins; everything else is isolated whether its
    author thought about it or not.
    """
    monkeypatch.setattr(
        config_module, "ENV_FILE", Path("/nonexistent/kai-tests-never-read-this/.env")
    )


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
            # An empty voice directory, so Kai is silent in tests: whether this
            # machine happens to have Piper and a voice in ~/kai/voices must not
            # change the result. Tests that want a voice supply their own.
            "KAI_VOICE_DIR": str(tmp_path_factory.mktemp("kai-voices")),
            # Same for persona packages: an empty directory, never ~/kai/personas.
            "KAI_PERSONAS_DIR": str(tmp_path_factory.mktemp("kai-personas")),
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
