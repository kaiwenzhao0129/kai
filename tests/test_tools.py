"""Tool system: permissions, confinement, and the confirmation gate.

These are security tests. They are written to assert that things are *refused*,
because for this module the interesting behaviour is what does not happen.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from kai.config import ToolsConfig, load_config
from kai.errors import (
    ConfirmationRequiredError,
    ToolInputError,
    ToolNotFoundError,
    ToolPermissionError,
    ToolsDisabledError,
)
from kai.tools import Parameter, Permission, Result, ToolManager, build_manager
from kai.tools.paths import resolve_within


class Dangerous:
    name = "self_destruct"
    description = "Pretend to do something irreversible."
    permission = Permission.DANGEROUS
    parameters: tuple[Parameter, ...] = ()

    def __init__(self) -> None:
        self.ran = 0

    def run(self, arguments: Mapping[str, Any]) -> Result:
        del arguments
        self.ran += 1
        return Result(tool=self.name, ok=True, output="boom")


@pytest.fixture
def allowed(tmp_path: Path) -> Path:
    (tmp_path / "notes.txt").write_text("hello from inside", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    return tmp_path


@pytest.fixture
def manager(allowed: Path) -> ToolManager:
    return build_manager(ToolsConfig(enabled=True, allowed_paths=(allowed,)))


# -- the master switch --------------------------------------------------------


def test_tools_are_disabled_by_default() -> None:
    """An unauthenticated backend must not expose actions by accident."""
    assert load_config(environ={}).tools.enabled is False


def test_disabled_manager_refuses_even_read_tools(allowed: Path) -> None:
    manager = build_manager(ToolsConfig(enabled=False, allowed_paths=(allowed,)))
    with pytest.raises(ToolsDisabledError, match="KAI_TOOLS_ENABLED"):
        manager.execute("system_status")


def test_unknown_tool_is_refused(manager: ToolManager) -> None:
    with pytest.raises(ToolNotFoundError):
        manager.execute("rm_minus_rf")


# -- read tools ---------------------------------------------------------------


def test_read_tool_needs_no_confirmation(manager: ToolManager) -> None:
    assert manager.execute("system_status").ok


def test_read_file_inside_allowed_path(manager: ToolManager, allowed: Path) -> None:
    result = manager.execute("read_file", {"path": str(allowed / "notes.txt")})
    assert result.output == "hello from inside"


def test_list_directory(manager: ToolManager, allowed: Path) -> None:
    result = manager.execute("list_directory", {"path": str(allowed)})
    names = {entry["name"] for entry in result.data["entries"]}
    assert {"notes.txt", "sub"} <= names


# -- confinement --------------------------------------------------------------


def test_reading_outside_allowed_paths_is_refused(manager: ToolManager) -> None:
    with pytest.raises(ToolInputError, match="outside the allowed"):
        manager.execute("read_file", {"path": "/etc/passwd"})


def test_traversal_is_refused(manager: ToolManager, allowed: Path) -> None:
    with pytest.raises(ToolInputError, match="outside the allowed"):
        manager.execute(
            "read_file", {"path": str(allowed / ".." / ".." / "etc" / "passwd")}
        )


def test_symlink_escape_is_refused(manager: ToolManager, allowed: Path) -> None:
    """The check must be about where a link points, not what it is called."""
    escape = allowed / "escape.txt"
    escape.symlink_to("/etc/passwd")
    with pytest.raises(ToolInputError, match="outside the allowed"):
        manager.execute("read_file", {"path": str(escape)})


def test_resolve_within_requires_configured_roots() -> None:
    with pytest.raises(ToolInputError, match="no allowed paths"):
        resolve_within("/tmp/x", ())


def test_allowed_root_itself_is_allowed(allowed: Path) -> None:
    assert resolve_within(str(allowed), (allowed,)) == allowed


# -- confirmation -------------------------------------------------------------


def test_write_requires_confirmation(manager: ToolManager, allowed: Path) -> None:
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute(
            "write_file", {"path": str(allowed / "new.txt"), "content": "x"}
        )
    assert caught.value.token
    assert "write_file" in caught.value.summary
    assert not (allowed / "new.txt").exists(), "must not write before confirming"


def test_confirmation_logs_tool_without_private_arguments(
    manager: ToolManager, allowed: Path, caplog
) -> None:
    private_name = "synthetic-private-filename.txt"
    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(ConfirmationRequiredError),
    ):
        manager.execute(
            "write_file",
            {
                "path": str(allowed / private_name),
                "content": "synthetic private body",
            },
        )
    assert "confirmation required for write_file" in caplog.text
    assert private_name not in caplog.text
    assert "synthetic private body" not in caplog.text


def test_confirmation_token_lets_it_through(
    manager: ToolManager, allowed: Path
) -> None:
    arguments = {"path": str(allowed / "new.txt"), "content": "written"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    manager.execute("write_file", arguments, confirmation=caught.value.token)
    assert (allowed / "new.txt").read_text() == "written"


def test_token_is_single_use(manager: ToolManager, allowed: Path) -> None:
    arguments = {"path": str(allowed / "a.txt"), "content": "x"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    token = caught.value.token
    manager.execute("write_file", arguments, confirmation=token)
    with pytest.raises(ToolPermissionError, match="already used"):
        manager.execute("write_file", arguments, confirmation=token)


def test_token_cannot_be_replayed_for_different_arguments(
    manager: ToolManager, allowed: Path
) -> None:
    """A token approves a specific action, not a category of action."""
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute(
            "write_file", {"path": str(allowed / "safe.txt"), "content": "x"}
        )
    token = caught.value.token
    with pytest.raises(ToolPermissionError, match="does not match"):
        manager.execute(
            "write_file",
            {"path": str(allowed / "different.txt"), "content": "x"},
            confirmation=token,
        )


def test_a_mismatched_attempt_does_not_burn_the_token(
    manager: ToolManager, allowed: Path
) -> None:
    """Otherwise one wrong call denies service against a real confirmation."""
    arguments = {"path": str(allowed / "wanted.txt"), "content": "x"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    token = caught.value.token

    with pytest.raises(ToolPermissionError, match="does not match"):
        manager.execute(
            "write_file",
            {"path": str(allowed / "other.txt"), "content": "x"},
            confirmation=token,
        )

    # The legitimate call must still go through.
    manager.execute("write_file", arguments, confirmation=token)
    assert (allowed / "wanted.txt").read_text() == "x"


def test_invented_token_is_refused(manager: ToolManager, allowed: Path) -> None:
    """A caller cannot talk its way past the gate by guessing."""
    with pytest.raises(ToolPermissionError, match="unknown"):
        manager.execute(
            "write_file",
            {"path": str(allowed / "x.txt"), "content": "x"},
            confirmation="pretty-please",
        )


def test_an_impossible_write_never_reaches_a_person(
    manager: ToolManager, allowed: Path
) -> None:
    """Arguments are checked before the confirmation gate, not after.

    A call missing a required parameter used to mint a token and raise
    `ConfirmationRequiredError` with a summary that had nothing in it - the
    string was literally "Run write_file:" - so somebody was asked to approve
    an action they could not see. Saying yes then consumed the token and
    *failed validation*, spending an approval on a call that could never run.
    """
    with pytest.raises(ToolInputError, match="requires 'path'"):
        manager.execute("write_file", {})
    with pytest.raises(ToolInputError, match="unexpected"):
        manager.execute("write_file", {"path": "x", "content": "y", "colour": "red"})


def test_a_valid_write_still_reaches_the_gate(
    manager: ToolManager, allowed: Path
) -> None:
    """The reorder must not let a well-formed write past on its way through."""
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute(
            "write_file", {"path": str(allowed / "n.txt"), "content": "hello"}
        )
    assert "n.txt" in caught.value.summary
    assert not (allowed / "n.txt").exists()


def test_revoking_destroys_the_permission(manager: ToolManager, allowed: Path) -> None:
    """Saying no must take the credential away, not wait for it to lapse.

    The token is the whole of the permission: `execute` checks it and the
    fingerprint, and never looks at a run or a record. So a refusal recorded
    only in a record leaves the write executable by anything still holding the
    token, while the record says it did not happen.
    """
    arguments = {"path": str(allowed / "refused.txt"), "content": "no"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    token = caught.value.token

    assert manager.revoke(token) is True
    assert manager.answerable_for(token) is None
    with pytest.raises(ToolPermissionError, match="unknown"):
        manager.execute("write_file", arguments, confirmation=token)
    assert not (allowed / "refused.txt").exists()


def test_revoking_twice_is_honest_about_it(manager: ToolManager, allowed: Path) -> None:
    """A caller needs to tell a refusal it acted on from a token already gone.

    Both are fine outcomes - spent, expired, or refused twice by two people
    looking at the same page - but only the caller knows which it expected.
    """
    arguments = {"path": str(allowed / "twice.txt"), "content": "x"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    assert manager.revoke(caught.value.token) is True
    assert manager.revoke(caught.value.token) is False
    assert manager.revoke("never-existed") is False


def test_revoking_one_leaves_the_others_alone(
    manager: ToolManager, allowed: Path
) -> None:
    """Refusing the fourth write must not silently refuse the fifth."""
    tokens = []
    for name in ("one.txt", "two.txt"):
        with pytest.raises(ConfirmationRequiredError) as caught:
            manager.execute(
                "write_file", {"path": str(allowed / name), "content": name}
            )
        tokens.append(caught.value.token)

    manager.revoke(tokens[0])
    assert manager.answerable_for(tokens[1]) is not None
    manager.execute(
        "write_file",
        {"path": str(allowed / "two.txt"), "content": "two.txt"},
        confirmation=tokens[1],
    )
    assert (allowed / "two.txt").read_text() == "two.txt"
    assert not (allowed / "one.txt").exists()


def test_confirmation_expires(allowed: Path) -> None:
    """Stated in the config rather than borrowed from the default, so the test
    says what it is testing and does not quietly pass when the default moves -
    which is exactly what happened when the default went from 5 minutes to an
    hour and this advanced the clock by precisely an hour."""
    clock = {"t": 1000.0}
    manager = build_manager(
        ToolsConfig(
            enabled=True, allowed_paths=(allowed,), confirmation_ttl_seconds=600.0
        )
    )
    manager._now = lambda: clock["t"]  # noqa: SLF001
    arguments = {"path": str(allowed / "x.txt"), "content": "x"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    clock["t"] += 601
    with pytest.raises(ToolPermissionError):
        manager.execute("write_file", arguments, confirmation=caught.value.token)


def test_a_longer_lifetime_is_honoured(allowed: Path) -> None:
    """An hour by default, because a batch takes longer to read than five
    minutes and an approval expiring mid-review spends a decision on nothing."""
    clock = {"t": 1000.0}
    manager = build_manager(
        ToolsConfig(
            enabled=True, allowed_paths=(allowed,), confirmation_ttl_seconds=3600.0
        )
    )
    manager._now = lambda: clock["t"]  # noqa: SLF001
    arguments = {"path": str(allowed / "x.txt"), "content": "x"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)

    clock["t"] += 1800  # half an hour later, still deciding
    result = manager.execute("write_file", arguments, confirmation=caught.value.token)

    assert result.ok


def test_the_deadline_is_asked_for_rather_than_calculated(allowed: Path) -> None:
    """A console showing a deadline it worked out by arithmetic would be
    confidently wrong after a restart, because pending confirmations live in
    memory and a restart discards every one."""
    clock = {"t": 1000.0}
    manager = build_manager(
        ToolsConfig(
            enabled=True, allowed_paths=(allowed,), confirmation_ttl_seconds=600.0
        )
    )
    manager._now = lambda: clock["t"]  # noqa: SLF001
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", {"path": str(allowed / "x.txt"), "content": "x"})
    token = caught.value.token

    assert manager.answerable_for(token) == 600.0
    clock["t"] += 550
    assert manager.answerable_for(token) == 50.0
    clock["t"] += 100
    assert manager.answerable_for(token) is None
    assert manager.answerable_for("never-issued") is None


# -- dangerous ----------------------------------------------------------------


def test_dangerous_tool_is_refused_unless_allowlisted(allowed: Path) -> None:
    tool = Dangerous()
    manager = ToolManager(ToolsConfig(enabled=True, allowed_paths=(allowed,)), (tool,))
    with pytest.raises(ToolPermissionError, match="not allow-listed"):
        manager.execute("self_destruct")
    assert tool.ran == 0


def test_allowlisted_dangerous_tool_still_needs_confirmation(
    allowed: Path,
) -> None:
    tool = Dangerous()
    manager = ToolManager(
        ToolsConfig(enabled=True, allowed_paths=(allowed,)),
        (tool,),
        dangerous_allowlist=frozenset({"self_destruct"}),
    )
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("self_destruct")
    assert tool.ran == 0
    manager.execute("self_destruct", confirmation=caught.value.token)
    assert tool.ran == 1


# -- arguments ----------------------------------------------------------------


def test_missing_required_argument(manager: ToolManager) -> None:
    with pytest.raises(ToolInputError, match="requires"):
        manager.execute("read_file", {})


def test_unexpected_argument_is_refused_not_ignored(
    manager: ToolManager, allowed: Path
) -> None:
    """A silently dropped argument is how a caller believes it constrained
    something it did not."""
    with pytest.raises(ToolInputError, match="unexpected"):
        manager.execute(
            "read_file",
            {"path": str(allowed / "notes.txt"), "sudo": True},
        )


def test_write_refuses_silent_overwrite(manager: ToolManager, allowed: Path) -> None:
    arguments = {"path": str(allowed / "notes.txt"), "content": "clobbered"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    with pytest.raises(ToolInputError, match="overwrite"):
        manager.execute("write_file", arguments, confirmation=caught.value.token)
    assert (allowed / "notes.txt").read_text() == "hello from inside"


def test_oversized_read_is_refused(manager: ToolManager, allowed: Path) -> None:
    big = allowed / "big.txt"
    big.write_text("x" * 200_000, encoding="utf-8")
    with pytest.raises(ToolInputError, match="limit"):
        manager.execute("read_file", {"path": str(big)})


# -- what a model may see -----------------------------------------------------


def test_listing_exposes_no_callables(manager: ToolManager) -> None:
    """Descriptions are data. Nothing here can be invoked."""
    for description in manager.list():
        assert set(description) == {
            "name",
            "description",
            "permission",
            "parameters",
        }
        for value in description.values():
            assert not callable(value)


def test_a_tool_raising_something_unexpected_becomes_a_tool_error(
    allowed: Path,
) -> None:
    """One buggy tool must not take the request down with it."""

    class Exploding:
        name = "explode"
        description = "raises"
        permission = Permission.READ
        parameters: tuple[Parameter, ...] = ()

        def run(self, arguments):
            raise ZeroDivisionError("boom")

    from kai.errors import ToolError

    manager = ToolManager(
        ToolsConfig(enabled=True, allowed_paths=(allowed,)), (Exploding(),)
    )
    with pytest.raises(ToolError, match="failed"):
        manager.execute("explode")


def test_disk_usage_on_a_missing_path_is_an_input_error(
    manager: ToolManager,
) -> None:
    with pytest.raises(ToolInputError, match="cannot stat"):
        manager.execute("disk_usage", {"path": "/no/such/place"})


def test_registering_a_duplicate_name_is_rejected(allowed: Path) -> None:
    manager = build_manager(ToolsConfig(enabled=True, allowed_paths=(allowed,)))
    with pytest.raises(ValueError, match="already registered"):
        manager.register(manager.get("system_status"))


# -- what a person approves must be where it lands ---------------------------


def test_a_bare_filename_means_the_allowed_directory(manager, allowed) -> None:
    """What a model actually produces, working the way it reads.

    Found by testing the live deployment: asked to read a file it had just
    listed, the model said `gatetest-approved.md`. That resolved against the
    backend's working directory - `~/kai/app` - and was refused. The process's
    working directory is a deployment detail and is not a place any caller
    means.
    """
    # `notes.txt` is the `allowed` fixture's own file, so this reads something
    # that genuinely lives in the allowed directory and nowhere else.
    result = manager.execute("read_file", {"path": "notes.txt"})

    assert "hello from inside" in result.output


def test_a_relative_write_lands_in_the_allowed_directory(manager, allowed) -> None:
    """A file that does not exist yet has to go somewhere predictable."""
    arguments = {"path": "fresh.md", "content": "hello"}
    with pytest.raises(ConfirmationRequiredError) as caught:
        manager.execute("write_file", arguments)
    manager.execute("write_file", arguments, confirmation=caught.value.token)

    assert (allowed / "fresh.md").read_text() == "hello"


def test_escaping_upwards_is_still_refused(manager, allowed) -> None:
    """The widening is in what can be *expressed*, never in what is reachable.

    The containment check runs on the resolved result, so joining a traversal
    to an allowed root resolves straight back out of it and is refused exactly
    as before. This is the assertion the whole change rests on.
    """
    for escape in ("../outside.txt", "../../etc/passwd", "sub/../../gone.txt"):
        with pytest.raises(ToolInputError, match="outside the allowed"):
            manager.execute("read_file", {"path": escape})


def test_an_absolute_path_outside_is_still_refused(manager) -> None:
    with pytest.raises(ToolInputError, match="outside the allowed"):
        manager.execute("read_file", {"path": "/etc/passwd"})


def test_a_relative_path_is_summarised_as_it_will_actually_land(tmp_path):
    """Found in production on 2026-09-07, and fixed properly on 2026-09-08.

    The model proposed `path='packing.md'` and the console showed
    "packing.md" - a write somebody could not locate, which is not a specific
    action and so not something they can meaningfully approve.

    The first answer was to *warn*: resolve the path for the summary and say
    "THIS WILL BE REFUSED", because a bare name resolved against the server's
    working directory and landed outside the allowed roots. That was an honest
    label on a broken behaviour. The second answer is that a relative path now
    means the allowed directory, so the write lands where the person reading
    the summary would expect - and there is nothing to warn about.

    What both versions assert is the same thing: the summary names the real
    destination.
    """
    from kai.tools.builtin.files import WriteFile
    from kai.tools.manager import ToolManager

    tool = WriteFile((tmp_path,))

    summary = ToolManager.summarise(tool, {"path": "packing.md", "content": "x"})

    assert str(tmp_path / "packing.md") in summary
    assert "THIS WILL BE REFUSED" not in summary


def test_a_path_that_resolves_elsewhere_says_where(tmp_path):
    from kai.tools.builtin.files import WriteFile
    from kai.tools.manager import ToolManager

    nested = tmp_path / "notes"
    nested.mkdir()
    tool = WriteFile((tmp_path,))

    summary = ToolManager.summarise(
        tool, {"path": str(nested / ".." / "p.md"), "content": "x"}
    )

    assert f"This resolves to {tmp_path / 'p.md'}" in summary


def test_the_model_is_told_which_directories_it_may_touch(tmp_path):
    """Without this the description says "inside the allowed paths" and never
    which, so a model proposes a bare filename that cannot land."""
    from kai.tools.builtin.files import ReadFile, WriteFile

    assert str(tmp_path) in WriteFile((tmp_path,)).description
    assert str(tmp_path) in ReadFile((tmp_path,)).description


def test_two_spellings_of_one_file_are_one_target(tmp_path):
    """Conflict grouping compares targets. `p.md` and `<root>/p.md` are one
    file, and grouping them by the string would call them two - so a batch
    would fail to warn that the second write undoes the first."""
    from kai.tools.base import target_of
    from kai.tools.builtin.files import WriteFile

    tool = WriteFile((tmp_path,))
    direct = target_of(tool, {"path": str(tmp_path / "p.md")})
    roundabout = target_of(tool, {"path": str(tmp_path / "notes" / ".." / "p.md")})

    assert direct == roundabout


def test_an_unresolvable_target_still_describes_itself(tmp_path):
    """A proposal that cannot even be *described* is worse than one described
    as written and refused where refusals belong."""
    from kai.tools.base import target_of
    from kai.tools.builtin.files import WriteFile

    assert target_of(WriteFile((tmp_path,)), {"path": "/etc/shadow"}) == "/etc/shadow"
