"""Skill endpoints, and the proof that a skill's tools are not a second door."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.governance import Governor
from kai.skills import Skills

MANIFEST = """
name = "{name}"
version = "1.0"
description = "A skill for testing."
max_permission = "{permission}"
provides = ["{name}_tool"]

[settings.library]
description = "Where to look."
required = false
"""

MODULE = """
from kai.tools import Permission, Result


class _Tool:
    name = "{name}_tool"
    description = "a tool from a skill"
    permission = Permission.{permission}
    parameters = ()

    def run(self, arguments):
        return Result(tool=self.name, ok=True, output="from the skill")


def tools(settings):
    return [_Tool()]


def actions(settings):
    return [("{name}_action", lambda arguments, context: "skill action ran")]
"""


def _skill(root, name, declared="read", actual="READ"):
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "skill.toml").write_text(
        MANIFEST.format(name=name, permission=declared)
    )
    (directory / "__init__.py").write_text(MODULE.format(name=name, permission=actual))


@pytest.fixture
def governor():
    built = Governor.in_memory()
    yield built
    built.close()


@pytest.fixture
def build(
    config, adapter, memory, personality, planner, speech, diary, governor, tmp_path
):
    def make(enabled=frozenset(), declared="read", actual="READ"):
        root = tmp_path / "skills"
        _skill(root, "demo", declared=declared, actual=actual)
        app = create_app(
            config=replace(
                config,
                tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
            ),
            brain=Brain(adapter, system_prompt="SYS"),
            memory=memory,
            personality=personality,
            planner=planner,
            speech=speech,
            diary=diary,
            governor=governor,
            skills=Skills(root, enabled=enabled),
        )
        return TestClient(app, raise_server_exceptions=False)

    return make


def test_an_unlisted_skill_is_listed_as_available(build):
    with build() as client:
        body = client.get("/skills").json()
    assert [s["name"] for s in body] == ["demo"]
    assert body[0]["state"] == "available"
    assert body[0]["loaded"] is False
    assert body[0]["tools"] == []
    assert body[0]["provides"] == ["demo_tool"], "it still says what it would add"


def test_an_enabled_skill_is_loaded(build):
    with build(enabled=frozenset({"demo"})) as client:
        body = client.get("/skills/demo").json()
    assert body["state"] == "loaded"
    assert body["tools"] == ["demo_tool"]
    assert body["actions"] == ["demo_action"]


def test_a_skills_tool_goes_into_the_ordinary_registry(build):
    """Not a parallel execution path - the same gate, tokens and audit log."""
    with build(enabled=frozenset({"demo"})) as client:
        names = {t["name"] for t in client.get("/tools").json()}
        assert "demo_tool" in names
        assert "read_file" in names, "the built-ins are still there"

        result = client.post("/tools/execute", json={"tool": "demo_tool"})
    assert result.status_code == 200
    assert result.json()["output"] == "from the skill"


def test_a_skills_action_is_available_to_a_task(build):
    with build(enabled=frozenset({"demo"})) as client:
        assert "demo_action" in client.get("/tasks/actions").json()


def test_an_unlisted_skills_tool_is_not_callable(build):
    with build() as client:
        names = {t["name"] for t in client.get("/tools").json()}
        assert "demo_tool" not in names
        assert (
            client.post("/tools/execute", json={"tool": "demo_tool"}).status_code == 404
        )


def test_a_skill_that_understates_itself_is_reported_not_loaded(build):
    with build(enabled=frozenset({"demo"}), declared="read", actual="DANGEROUS") as c:
        body = c.get("/skills/demo").json()
        names = {t["name"] for t in c.get("/tools").json()}

    assert body["state"] == "broken"
    assert "understates what it does" in body["error"]
    assert "demo_tool" not in names


def test_the_settings_a_skill_needs_are_named_with_their_variables(build):
    with build() as client:
        body = client.get("/skills/demo").json()
    setting = body["settings"][0]
    assert setting["name"] == "library"
    assert setting["env_key"] == "KAI_SKILL_DEMO_LIBRARY"


def test_an_unknown_skill_is_404(build):
    with build() as client:
        response = client.get("/skills/nope")
    assert response.status_code == 404
    assert response.json()["error"] == "SkillNotFoundError"


def test_there_is_no_route_that_enables_a_skill(build):
    """Enabling means running code. It requires a person and a restart."""
    with build() as client:
        for path in ("/skills/demo/enable", "/skills/demo/load", "/skills/reload"):
            assert client.post(path).status_code in (404, 405), path


# -- Module 22: a skill is in the loop, and gated exactly like everything else


def _loop_tools(config, tmp_path, *, declared="read", actual="READ", governor=None):
    """A tool manager holding one skill's tools, built the way the app builds it."""
    from kai.tools import build_manager

    root = tmp_path / "skills"
    _skill(root, "demo", declared=declared, actual=actual)
    skills = Skills(root, enabled=frozenset({"demo"}))
    skills.load_enabled()
    return build_manager(
        replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
        tools=(*skills.tools(),),
        governor=governor,
    )


class _AsksForTheSkill:
    """A model that requests the skill's tool once, then answers."""

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, messages, schemas=None):
        from kai.brain.messages import Completion, ToolCall

        self.calls += 1
        if self.calls == 1:
            return Completion(
                text="",
                model="fake",
                tool_calls=[ToolCall(name="demo_tool", arguments={})],
            )
        return Completion(text="done", model="fake")


def test_a_skills_tool_is_reachable_from_the_agent_loop(config, tmp_path):
    """Module 16 put skill tools in the ordinary registry, and that is what puts
    them in the loop - `agent.py` never needs to hear of skills at all.

    Asserted here because nothing did. The property held by construction and by
    nobody's test, which is the state a refactor removes without noticing.
    """
    from kai.backend import agent

    tools = _loop_tools(config, tmp_path)
    offered = [s["function"]["name"] for s in agent.tool_schemas(tools)]
    assert "demo_tool" in offered

    outcome = agent.run(_AsksForTheSkill(), tools, [])
    assert [e["tool"] for e in outcome.executed] == ["demo_tool"]


def test_a_skill_that_writes_stops_the_loop(config, tmp_path, governor):
    """A skill must not become a way around the permission gate.

    Same assertion as for a built-in write, deliberately: the whole design is
    that a skill's tool is not special, so the proof that it is not special has
    to be the same proof.
    """
    from kai.backend import agent

    tools = _loop_tools(
        config, tmp_path, declared="write", actual="WRITE", governor=governor
    )
    outcome = agent.run(_AsksForTheSkill(), tools, [])

    assert outcome.stopped == "confirmation_required"
    assert outcome.pending["tool"] == "demo_tool"
    # Nothing ran. The model named it; that is all a model can do.
    assert outcome.executed == []


def test_a_skill_that_writes_can_only_be_collected_never_run(
    config, tmp_path, governor
):
    """Under COLLECT the loop keeps going, and still nothing has happened."""
    from kai.backend import agent
    from kai.backend.agent import WritePolicy

    tools = _loop_tools(
        config, tmp_path, declared="write", actual="WRITE", governor=governor
    )
    outcome = agent.run(_AsksForTheSkill(), tools, [], write_policy=WritePolicy.COLLECT)

    assert [p.tool for p in outcome.proposals] == ["demo_tool"]
    assert outcome.executed == []
    # A token is a claim check, not permission: the manager still checks the
    # fingerprint, still expires it, still consumes it on first use.
    assert outcome.proposals[0].token
