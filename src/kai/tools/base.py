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

    name: str
    description: str
    permission: Permission
    parameters: tuple[Parameter, ...]

    target: str | None
    """Which parameter names the thing this tool changes, if any.

    `write_file` sets it to `"path"`, because two calls to `write_file` with the
    same path are two versions of one change rather than two changes. Nothing
    else can work that out: `path` identifies a file, another tool might use
    `url` or `id`, and a caller looking at a bare mapping of arguments has no
    way to tell which key is the noun.

    Optional, and meaningless for a READ tool - reading the same file twice
    conflicts with nothing. Left unset, a tool's calls are only ever compared by
    their whole argument list.
    """

    def run(self, arguments: Mapping[str, Any]) -> Result:
        """Do the thing. Raise ToolInputError for bad arguments."""
        ...


def target_of(tool: Tool, arguments: Mapping[str, Any]) -> str | None:
    """What this call would change, as a comparable string.

    `None` when the tool does not declare a target or the call omits it, which
    means "do not group this with anything".
    """
    key = getattr(tool, "target", None)
    if not key:
        return None
    value = arguments.get(key)
    return None if value is None else str(value)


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
            }
            for parameter in tool.parameters
        ],
    }
