"""Nothing is built, registered, and unreachable.

This repository's own report names the failure it keeps making:

    Nine capabilities were built, tested, documented — and reachable by nobody.
    Not one was caught by the test suite. Every one surfaced within minutes of
    somebody *using* the thing.

It happened twice more on 2026-09-18, in one session. `read_own_condition` was
registered in the tool manager and no surface asked for tools, so the model
could never call it; and `/` — the page that replaced `/chat` as the front door
— sent no `use_tools` at all, which made *every* tool unreachable from the
surface people actually use. 1,655 tests passed through both.

So this file is not about a feature. It is four structural questions asked of
the wiring itself, chosen because each one is a way something can be complete
and unreachable at the same time:

1. does every page that talks to Kai let Kai use its tools?
2. is every tool factory actually called by the app?
3. does every scheduled action get the parts it asks for?
4. is every route module actually mounted?

All four are answered from the source, because the property is *"is this
wired"* and no response body can show a thing that was never connected. That is
the same reason `test_no_new_unrouted_caller_appears` parses rather than greps.

## Each one was checked by reintroducing its bug

A guard that is green on a healthy repository has proven nothing, so each was
run against the fault it exists for, and each failed:

| guard | fault reintroduced | |
|---|---|---|
| 1 | `use_tools` removed from `home_page.py` | caught |
| 2 | `condition_tools(...)` removed from `app.py` | caught |
| 3 | `"interface"` removed from `build_context` | caught |
| 4 | one `include_router` line removed | caught |

Each also asserts that it found *something* to check - `assert wanted`,
`assert exported`, `assert surfaces` - because the way a structural test of
this kind dies is silently, by matching nothing at all after a rename and
passing for ever.
"""

from __future__ import annotations

import ast
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[1]
BACKEND = REPO / "src" / "kai" / "backend"


def _tree(path: pathlib.Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"no function named {name!r}")


# -- 1. a page that can talk to Kai can let Kai use its tools ----------------


def test_every_chat_surface_offers_tools():
    """The regression of 2026-09-18, as a rule.

    `use_tools` defaults to `False` in `ChatRequest`, which is the right
    default for an API and a trap for a page: a surface that simply omits the
    field gets a Kai that cannot use a single tool, and nothing anywhere says
    so. The model is never told the tools exist, so it does not try, and there
    is no signal that it would have — the asymmetry `context.py` warns about,
    one layer out.

    Whether the box is ticked is the person's business. Whether the box exists
    is this test's.
    """
    surfaces = sorted(
        path
        for path in BACKEND.glob("*_page.py")
        if "/chat/stream" in path.read_text(encoding="utf-8")
    )
    assert surfaces, "no page posts to /chat/stream; this guard has gone stale"

    missing = [
        path.name
        for path in surfaces
        if "use_tools" not in path.read_text(encoding="utf-8")
    ]
    assert missing == [], (
        f"{missing} can talk to Kai and cannot let Kai use tools; "
        "every tool in the registry is unreachable from there"
    )


# -- 2. every tool factory is called ------------------------------------------


def test_every_tool_factory_is_wired_into_the_app():
    """A `*_tools` factory that nothing calls is a tool nobody can reach.

    The registry is assembled in exactly one place (`app.py`), which is what
    makes this checkable: a new tool module is two edits, and forgetting the
    second one produces a capability that exists, passes its own tests, and is
    invisible to Kai.
    """
    builtin = REPO / "src" / "kai" / "tools" / "builtin" / "__init__.py"
    exported = {
        name.value
        for node in ast.walk(_tree(builtin))
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        )
        and isinstance(node.value, ast.List)
        for name in node.value.elts
        if isinstance(name, ast.Constant) and str(name.value).endswith("_tools")
    }
    assert exported, "no tool factories are exported; this guard has gone stale"

    app = (BACKEND / "app.py").read_text(encoding="utf-8")
    unwired = sorted(name for name in exported if f"{name}(" not in app)
    assert unwired == [], f"{unwired} build tools that app.py never registers"


# -- 3. every action gets what it asks for ------------------------------------


def _asks_the_context(call: ast.Call) -> bool:
    """Whether this call reads a part out of the action's `Context`.

    `context.need("memory")` and `context.parts.get("outbound")`, and nothing
    else. The receiver has to be checked rather than the method name: an action
    also calls `arguments.get("title")` to read what a *person* wrote in the
    task, and counting those would have this test demanding that the scheduler
    gather a part called `title`.
    """
    if not isinstance(call.func, ast.Attribute) or not call.args:
        return False
    first = call.args[0]
    if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
        return False
    receiver = call.func.value
    if call.func.attr == "need":
        return isinstance(receiver, ast.Name) and receiver.id == "context"
    if call.func.attr == "get":
        return (
            isinstance(receiver, ast.Attribute)
            and receiver.attr == "parts"
            and isinstance(receiver.value, ast.Name)
            and receiver.value.id == "context"
        )
    return False


def test_every_action_can_reach_the_parts_it_needs():
    """A scheduled action that asks for a part the scheduler does not gather
    fails at fire time — which is unattended, at whatever hour the task is due,
    and reported only as a failing task.

    `self_advice` needed `interface`, and `build_context` did not gather it
    until this rule was written down. The next action to need something new
    should find out here rather than at three in the morning.
    """
    actions = _tree(BACKEND / "actions.py")
    wanted: dict[str, set[str]] = {}
    for node in ast.walk(actions):
        if not isinstance(node, ast.FunctionDef):
            continue
        asked = {
            call.args[0].value
            for call in ast.walk(node)
            if isinstance(call, ast.Call) and _asks_the_context(call)
        }
        if asked:
            wanted[node.name] = asked
    assert wanted, "no action reads a context part; this guard has gone stale"

    gathered = _function(_tree(BACKEND / "scheduler.py"), "build_context")
    supplied = {
        node.value
        for node in ast.walk(gathered)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }

    short = {
        action: sorted(names - supplied)
        for action, names in wanted.items()
        if names - supplied
    }
    assert short == {}, f"build_context does not gather what these ask for: {short}"


# -- 4. every route module is mounted -----------------------------------------


def test_every_route_module_is_included():
    """A router that exists and is never included answers 404 while looking
    finished. `create_app` includes them one line at a time, which is the right
    shape - ownership decided once, where the component appears - and also the
    shape where one line can simply be absent.
    """
    tree = _tree(BACKEND / "app.py")
    factory = _function(tree, "create_app")

    imported: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "kai.backend.routes":
            for alias in node.names:
                imported[alias.asname or alias.name] = alias.name

    included = {
        argument.value.id
        for node in ast.walk(factory)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "include_router"
        for argument in node.args
        if isinstance(argument, ast.Attribute) and isinstance(argument.value, ast.Name)
    }

    on_disk = {
        path.stem
        for path in (BACKEND / "routes").glob("*.py")
        if path.stem != "__init__"
    }

    not_imported = sorted(on_disk - set(imported.values()))
    assert not_imported == [], f"route modules nothing imports: {not_imported}"

    not_included = sorted(
        module for alias, module in imported.items() if alias not in included
    )
    assert not_included == [], f"routers imported and never included: {not_included}"
