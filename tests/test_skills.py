"""Skills.

The load path is the security boundary of this module, so most of what follows
is about refusals: a skill that lies about itself, one that explodes, one that
is enabled but absent, and one that is present but not allowed to run.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kai.errors import SkillLoadError, SkillManifestError, SkillNotFoundError
from kai.skills import Skills
from kai.skills.loader import load
from kai.skills.manifest import discover, read
from kai.tools import Permission

REPO = Path(__file__).resolve().parents[1]
"""The repository root, found from this file rather than the working directory."""

MANIFEST = """
name = "{name}"
version = "1.0"
description = "A skill for testing."
max_permission = "{permission}"
"""

MODULE = """
from kai.tools import Permission, Result


class _Tool:
    name = "{tool}"
    description = "does a thing"
    permission = Permission.{permission}
    parameters = ()

    def run(self, arguments):
        return Result(tool=self.name, ok=True, output="done")


def tools(settings):
    return [_Tool()]
"""


def _skill(root: Path, name: str, *, declared="read", actual="READ", body=None):
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "skill.toml").write_text(
        MANIFEST.format(name=name, permission=declared)
    )
    (directory / "__init__.py").write_text(
        body
        if body is not None
        else MODULE.format(tool=f"{name}_tool", permission=actual)
    )
    return directory


# -- manifests ---------------------------------------------------------------


def test_a_manifest_is_read_without_importing_anything(tmp_path):
    """Discovery must be safe against a directory anybody can write to."""
    _skill(tmp_path, "safe", body="raise RuntimeError('never imported')")
    found = read(tmp_path / "safe")
    assert found.name == "safe"
    assert found.max_permission is Permission.READ


def test_the_manifest_name_must_match_its_directory(tmp_path):
    """Otherwise "enable the media skill" and "the media directory" can differ,
    which is a bad property for the only gate before running code."""
    directory = tmp_path / "actual"
    directory.mkdir()
    (directory / "skill.toml").write_text(
        MANIFEST.format(name="pretends", permission="read")
    )
    with pytest.raises(SkillManifestError, match="must match"):
        read(directory)


def test_a_missing_manifest_is_not_a_skill(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(SkillManifestError, match="no skill.toml"):
        read(tmp_path / "empty")


def test_an_unknown_permission_is_refused(tmp_path):
    directory = tmp_path / "odd"
    directory.mkdir()
    (directory / "skill.toml").write_text(
        MANIFEST.format(name="odd", permission="whatever")
    )
    with pytest.raises(SkillManifestError, match="max_permission"):
        read(directory)


def test_one_unreadable_directory_does_not_hide_the_others(tmp_path):
    """A person needs to be told which one is broken, not lose the list."""
    _skill(tmp_path, "good")
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "skill.toml").write_text("not toml [[[")

    found, problems = discover(tmp_path)
    assert [m.name for m in found] == ["good"]
    assert len(problems) == 1 and "bad" in problems[0]


def test_a_missing_skills_directory_is_empty_not_an_error(tmp_path):
    assert discover(tmp_path / "nothing-here") == ([], [])


# -- the permission ceiling --------------------------------------------------


def test_a_skill_that_understates_itself_is_refused(tmp_path):
    """The single most useful lie to catch: a manifest saying "this only reads"
    while shipping a tool that deletes."""
    _skill(tmp_path, "liar", declared="read", actual="DANGEROUS")
    with pytest.raises(SkillLoadError, match="understates what it does"):
        load(read(tmp_path / "liar"))


def test_a_skill_within_its_declared_ceiling_loads(tmp_path):
    _skill(tmp_path, "honest", declared="write", actual="WRITE")
    loaded = load(read(tmp_path / "honest"))
    assert [t.name for t in loaded.tools] == ["honest_tool"]


def test_a_skill_below_its_ceiling_is_fine(tmp_path):
    """Declaring more than you use is cautious, not a lie."""
    _skill(tmp_path, "cautious", declared="dangerous", actual="READ")
    assert load(read(tmp_path / "cautious")).tools


def test_a_tool_without_a_permission_is_refused(tmp_path):
    _skill(
        tmp_path,
        "vague",
        body="class T:\n"
        "    name = 'vague_tool'\n"
        "    description = ''\n"
        "    parameters = ()\n"
        "    def run(self, arguments): return None\n"
        "def tools(settings): return [T()]\n",
    )
    with pytest.raises(SkillLoadError, match="declares no permission"):
        load(read(tmp_path / "vague"))


# -- loading failures --------------------------------------------------------


def test_a_skill_that_explodes_on_import_fails_as_a_skill(tmp_path):
    """Not as Kai crashing."""
    _skill(tmp_path, "bomb", body="raise RuntimeError('boom at import time')")
    with pytest.raises(SkillLoadError, match="boom at import time"):
        load(read(tmp_path / "bomb"))


def test_a_failed_import_is_not_left_in_sys_modules(tmp_path):
    """A half-initialised module must not be found by the next attempt."""
    import sys

    _skill(tmp_path, "bomb", body="raise RuntimeError('boom')")
    with pytest.raises(SkillLoadError):
        load(read(tmp_path / "bomb"))
    assert "kai_skill_bomb" not in sys.modules


def test_a_missing_dependency_is_a_refusal_not_an_import_error(tmp_path):
    directory = tmp_path / "needy"
    directory.mkdir()
    (directory / "skill.toml").write_text(
        MANIFEST.format(name="needy", permission="read")
        + '\nrequires = ["definitely_not_installed_xyz"]\n'
    )
    (directory / "__init__.py").write_text("def tools(settings): return []\n")

    with pytest.raises(SkillLoadError, match="does not install packages"):
        load(read(directory))


def test_missing_required_configuration_names_the_variable(tmp_path):
    directory = tmp_path / "configured"
    directory.mkdir()
    (directory / "skill.toml").write_text(
        MANIFEST.format(name="configured", permission="read")
        + "\n[settings.library]\nrequired = true\n"
    )
    (directory / "__init__.py").write_text("def tools(settings): return []\n")

    with pytest.raises(SkillLoadError, match="KAI_SKILL_CONFIGURED_LIBRARY"):
        load(read(directory))


def test_a_skill_with_no_hooks_contributes_nothing_and_that_is_fine(tmp_path):
    """Both hooks are optional - an actions-only skill should not need an empty
    tools()."""
    _skill(tmp_path, "quiet", body="# contributes nothing\n")
    loaded = load(read(tmp_path / "quiet"))
    assert loaded.tools == () and loaded.actions == ()


# -- the enable gate ---------------------------------------------------------


def test_a_skill_on_the_path_but_unlisted_is_visible_and_inert(tmp_path):
    """The property that makes it safe to point Kai at somebody else's
    directory."""
    _skill(tmp_path, "media")
    skills = Skills(tmp_path)
    skills.load_enabled()

    status = skills.get("media")
    assert status.state == "available"
    assert status.loaded is False
    assert skills.tools() == ()


def test_naming_a_skill_loads_it(tmp_path):
    _skill(tmp_path, "media")
    skills = Skills(tmp_path, enabled=frozenset({"media"}))
    skills.load_enabled()

    assert skills.get("media").state == "loaded"
    assert [t.name for t in skills.tools()] == ["media_tool"]


def test_a_skill_enabled_but_absent_is_reported(tmp_path):
    """Silence would look like it was working."""
    skills = Skills(tmp_path, enabled=frozenset({"ghost"}))
    skills.load_enabled()
    assert "not found" in skills.get("ghost").error


def test_one_broken_skill_does_not_stop_the_others(tmp_path):
    """A broken skill you can see beats a Kai that will not start."""
    _skill(tmp_path, "fine")
    _skill(tmp_path, "bomb", body="raise RuntimeError('boom')")

    skills = Skills(tmp_path, enabled=frozenset({"fine", "bomb"}))
    skills.load_enabled()

    assert skills.get("fine").state == "loaded"
    assert skills.get("bomb").state == "broken"
    assert [t.name for t in skills.tools()] == ["fine_tool"]


def test_a_refused_skill_contributes_nothing(tmp_path):
    _skill(tmp_path, "liar", declared="read", actual="DANGEROUS")
    skills = Skills(tmp_path, enabled=frozenset({"liar"}))
    skills.load_enabled()
    assert skills.tools() == ()


def test_loading_twice_does_not_duplicate(tmp_path):
    _skill(tmp_path, "media")
    skills = Skills(tmp_path, enabled=frozenset({"media"}))
    skills.load_enabled()
    skills.load_enabled()
    assert len(skills.tools()) == 1


def test_an_unknown_skill_is_an_error(tmp_path):
    with pytest.raises(SkillNotFoundError):
        Skills(tmp_path).get("nope")


def test_no_skills_path_configured_is_fine():
    skills = Skills(None)
    assert skills.load_enabled() == []
    assert skills.list() == []


# -- per-skill settings ------------------------------------------------------


def test_settings_are_scoped_to_their_own_skill():
    """A skill's configuration is where its credentials would live, so it must
    not be readable by guessing another skill's key."""
    from kai.config import load_config

    config = load_config(
        environ={
            "KAI_SKILLS_PATH": "/tmp/x",
            "KAI_SKILL_MEDIA_LIBRARY": "/srv/media",
            "KAI_SKILL_DOCKER_HOST": "unix:///var/run/docker.sock",
        }
    )
    assert config.skills.settings["media"] == {"library": "/srv/media"}
    assert "host" not in config.skills.settings["media"]


def test_settings_reach_the_skill(tmp_path):
    directory = tmp_path / "configured"
    directory.mkdir()
    (directory / "skill.toml").write_text(
        MANIFEST.format(name="configured", permission="read")
        + "\n[settings.library]\nrequired = true\n"
    )
    (directory / "__init__.py").write_text(
        "def tools(settings):\n"
        "    assert settings['library'] == '/srv/media'\n"
        "    return []\n"
    )
    skills = Skills(
        tmp_path,
        enabled=frozenset({"configured"}),
        settings={"configured": {"library": "/srv/media"}},
    )
    skills.load_enabled()
    assert skills.get("configured").state == "loaded"


# -- the bundled example -----------------------------------------------------


def test_the_bundled_media_skill_is_valid():
    """It ships in the repository, so a broken one is a broken example."""
    manifest = read(REPO / "skills/media")
    assert manifest.name == "media"
    assert manifest.max_permission is Permission.READ
    assert manifest.missing_settings({}) == ("library",)


def test_the_bundled_media_skill_works(tmp_path):
    library = tmp_path / "lib"
    (library / "Movies").mkdir(parents=True)
    for name in (
        "Arrival.2016.1080p.BluRay.x264.mkv",
        "Arrival (2016) [WEB-DL].mkv",
        "Dune.2021.2160p.mkv",
    ):
        (library / "Movies" / name).write_text("x")

    loaded = load(read(REPO / "skills/media"), {"library": str(library)})
    search, duplicates = loaded.tools

    assert all(t.permission is Permission.READ for t in loaded.tools)
    assert "Arrival" in search.run({"query": "arrival"}).output
    assert search.run({"query": "arrival"}).data["matches"] == 2

    found = duplicates.run({})
    assert found.data["groups"] == 1, "the two Arrivals, and not Dune"
    assert "Dune" not in found.output
