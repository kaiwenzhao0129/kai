"""What a tool is, and what permission it carries."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable


class Permission(StrEnum):
    """How much damage running this could do.

    The level is declared by the tool and enforced by the manager. A tool
    cannot grant itself permission, and the model is never asked what level
    something should be - that would be the model deciding its own limits.
    """

    READ = "read"
    """Observes only. Cannot change anything. Runs without confirmation."""

    WRITE = "write"
    """Changes something recoverable. Requires confirmation."""

    DANGEROUS = "dangerous"
    """Destructive, irreversible, or outward-facing. Requires confirmation and
    must additionally be allow-listed by name before it can run at all."""


@dataclass(frozen=True, slots=True)
class Parameter:
    name: str
    description: str
    required: bool = True
    type: str = "string"
    """`string`, `integer`, `number` or `boolean`. Enforced by the manager."""
    enum: tuple[str, ...] = ()
    """The only values allowed, when not empty. Offered to the model too."""


@dataclass(frozen=True, slots=True)
class Result:
    """What a tool produced."""

    tool: str
    ok: bool
    output: str
    data: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class Tool(Protocol):
    """Structural interface. Implementations need not inherit from this."""

    # Read-only, and that is not a formality. A protocol *attribute* is
    # mutable, and mutable means invariant: a tool declaring one parameter has
    # type `tuple[Parameter]`, which is not `tuple[Parameter, ...]`, so it
    # silently failed to match. Nothing should be reassigning a tool's own
    # description of itself anyway. An implementation still just sets a class
    # attribute.

    @property
    def name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def permission(self) -> Permission: ...

    @property
    def parameters(self) -> tuple[Parameter, ...]: ...

    # `target` is deliberately not declared here. A protocol member is
    # *required*, and every READ tool would have stopped matching `Tool` the
    # moment it was added - which is exactly what happened, silently, until a
    # type checker was pointed at it. `target_of()` probes for it instead.

    def run(self, arguments: Mapping[str, Any]) -> Result:
        """Do the thing. Raise ToolInputError for bad arguments."""
        ...


def target_of(tool: Tool, arguments: Mapping[str, Any]) -> str | None:
    """What this call would change, as a comparable string.

    A tool may set `target` to the name of the parameter identifying what it
    changes - `write_file` uses `"path"`. Optional, and meaningless for a READ
    tool: reading the same file twice conflicts with nothing.

    `None` when the tool declares no target or the call omits it, which means
    "do not group this with anything".
    """
    key = getattr(tool, "target", None)
    if not key:
        return None
    value = arguments.get(key)
    if value is None:
        return None

    # Where it actually lands, when the tool can say.
    #
    # The raw argument is not the answer. A model that proposes
    # `path='packing.md'` is proposing a write to the backend's working
    # directory, and a person shown "packing.md" cannot tell that. The whole
    # point of the summary is that somebody approves a *specific* action, and a
    # relative path is not specific.
    #
    # It also decides conflicts: `packing.md` and
    # `/home/kaiwen/kai/workspace/packing.md` are one file, and grouping them by
    # the string would call them two - so a batch would fail to warn that the
    # second write undoes the first.
    resolve = getattr(tool, "resolve_target", None)
    if callable(resolve):
        try:
            return str(resolve(arguments))
        except Exception:  # noqa: BLE001 - see below
            # A path that cannot be resolved is one the tool will refuse anyway,
            # and refusing here instead would mean a proposal that cannot even
            # be *described* - which is worse than describing it as written and
            # letting the refusal happen where refusals belong.
            return str(value)
    return str(value)


def describe(tool: Tool) -> dict[str, Any]:
    """A tool's public description.

    This is what the model is allowed to see: names, descriptions, parameters
    and the permission level. Never the implementation, and never a callable.
    """
    return {
        "name": tool.name,
        "description": tool.description,
        "permission": tool.permission.value,
        "parameters": [
            {
                "name": parameter.name,
                "description": parameter.description,
                "required": parameter.required,
                "type": parameter.type,
                **({"enum": list(parameter.enum)} if parameter.enum else {}),
            }
            for parameter in tool.parameters
        ],
    }
