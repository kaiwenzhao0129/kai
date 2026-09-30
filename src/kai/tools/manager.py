"""The gate between a request to act and anything actually happening.

The spec is unambiguous: the AI model must never directly control the computer.
So nothing in Kai hands a model a callable. A model can, at most, produce the
*name* of a tool and some arguments; this manager decides whether that runs.

Enforcement order, all of which must pass:

1. the tool system is enabled at all
2. the tool exists
3. a DANGEROUS tool is additionally allow-listed by name
4. anything above READ carries a valid, unexpired, single-use confirmation
5. arguments validate

Confirmation is a token rather than a boolean flag. A boolean can be set by
whoever is making the call - including a model that learned that
`{"confirm": true}` makes the refusal go away. A token has to be issued by the
manager first, in response to a specific tool and specific arguments, which
means a human saw a summary of what was about to happen.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from kai.config import Config, ToolsConfig
from kai.errors import (
    ConfirmationRequiredError,
    KaiError,
    ToolError,
    ToolInputError,
    ToolNotFoundError,
    ToolPermissionError,
    ToolsDisabledError,
)
from kai.logging import get_logger
from kai.tools.base import Permission, Result, Tool, describe

log = get_logger(__name__)

CONFIRMATION_TTL_SECONDS = 300
"""The old fixed lifetime, kept as the fallback for a manager built without a
configured one. `ToolsConfig.confirmation_ttl_seconds` is the real setting and
says why five minutes was wrong for a batch."""


@dataclass(frozen=True, slots=True)
class _Pending:
    token: str
    tool: str
    fingerprint: str
    issued_at: float


def _fingerprint(tool: str, arguments: Mapping[str, Any]) -> str:
    """Bind a confirmation to exactly these arguments.

    Without this, a token issued for "delete the scratch file" could be
    replayed to delete something else.
    """
    payload = json.dumps(
        {"tool": tool, "arguments": arguments}, sort_keys=True, default=str
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ToolManager:
    """Owns the registry and the permission decisions."""

    def __init__(
        self,
        config: ToolsConfig,
        tools: tuple[Tool, ...] = (),
        dangerous_allowlist: frozenset[str] = frozenset(),
        governor=None,
        time_source=time.monotonic,
    ) -> None:
        self._config = config
        self._tools: dict[str, Tool] = {}
        self._dangerous_allowlist = dangerous_allowlist
        # Optional so the gate works standalone. When absent nothing is
        # governed and nothing is logged, which is the behaviour every caller
        # had before Module 19 and is still correct for a test.
        self._governor = governor
        self._pending: dict[str, _Pending] = {}
        self._now = time_source
        self._ttl = float(
            getattr(config, "confirmation_ttl_seconds", CONFIRMATION_TTL_SECONDS)
        )
        for tool in tools:
            self.register(tool)

    # -- registry ---------------------------------------------------------

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"a tool named {tool.name!r} is already registered")
        self._tools[tool.name] = tool
        log.debug("registered tool %s (%s)", tool.name, tool.permission.value)

    @property
    def enabled(self) -> bool:
        return self._config.enabled

    def list(self) -> list[dict[str, Any]]:
        """Public descriptions. Safe to show a model."""
        return [
            describe(tool)
            for tool in sorted(self._tools.values(), key=lambda t: t.name)
        ]

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolNotFoundError(f"no tool named {name!r}") from None

    # -- execution --------------------------------------------------------

    def execute(
        self,
        name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        confirmation: str | None = None,
    ) -> Result:
        arguments = dict(arguments or {})

        if not self._config.enabled:
            raise ToolsDisabledError(
                "the tool system is disabled. Set KAI_TOOLS_ENABLED=true to "
                "turn it on, and read docs/tools.md first."
            )

        tool = self.get(name)

        # Policy first, and before any confirmation is consumed: a call refused
        # for being stopped or rate-limited must not spend a token the user
        # granted for something they still want to happen.
        if self._governor is not None:
            self._governor.authorise(name, tool.permission.value)

        if (
            tool.permission is Permission.DANGEROUS
            and tool.name not in self._dangerous_allowlist
        ):
            raise ToolPermissionError(
                f"{name!r} is marked dangerous and is not allow-listed. "
                "Add it to KAI_TOOLS_DANGEROUS to permit it."
            )

        # Before the confirmation gate, not after. A call the tool could never
        # run must never reach a person: they would be shown a summary with no
        # arguments in it - literally "Run write_file:" - and asked to approve
        # it, and their yes would consume the token and *then* fail validation.
        # An approval spent on nothing is worse than a refusal, because the
        # next honest request has to ask them all over again.
        #
        # Nothing here has side effects, so moving it earlier only changes what
        # gets refused first, and "you did not say which file" is a better
        # answer than a permission prompt about an unnamed one.
        arguments = self._validate(tool, arguments)

        if tool.permission is not Permission.READ:
            self._require_confirmation(tool, arguments, confirmation)

        log.info(
            "running tool %s (%s) args=%s",
            tool.name,
            tool.permission.value,
            sorted(arguments),
        )
        try:
            result = self._execute(tool, arguments)
        except KaiError:
            # Every domain error passes through unchanged, not only `ToolError`.
            #
            # The governor raises `ExecutionTimeoutError` and `RateLimitError`
            # from inside this block, and both are mapped to their own statuses
            # - 504 and 429 - by `backend/errors.py`. Catching only `ToolError`
            # here rewrapped them as a generic tool failure, so those mappings
            # could never fire through `execute()` and a tool that ran out of
            # time was indistinguishable from one that crashed. Found by Module
            # 30, which is about failures reporting themselves honestly.
            raise
        except Exception as exc:
            # A tool is arbitrary code. One that raises something unexpected
            # must fail as a tool failure, not as an unhandled 500 that takes
            # the request - or an agent loop - down with it.
            log.exception("tool %s raised an unexpected error", tool.name)
            raise ToolError(f"{tool.name!r} failed: {exc}") from exc

        log.info("tool %s finished ok=%s", tool.name, result.ok)
        return result

    def _execute(self, tool: Tool, arguments: Mapping[str, Any]) -> Result:
        """Run the tool, under the governor's wall clock when there is one."""
        if self._governor is None:
            return tool.run(arguments)
        return self._governor.run(
            tool.name,
            tool.permission.value,
            lambda: tool.run(arguments),
            self.summarise(tool, arguments),
        )

    def _validate(self, tool: Tool, arguments: Mapping[str, Any]) -> dict[str, Any]:
        """Refuse what the tool cannot take; return the arguments it can.

        Types are enforced, not merely described. Before Module F they were
        only offered to the model, and a model that sent `"overwrite": "false"`
        got the string through to `write_file`, where a non-empty string is
        true. The confirmation gate would still have stopped it, but a person
        would have been asked to approve an overwrite nobody meant.

        Forgiving in one direction only: `"5"` for an integer and `"false"` for
        a boolean are what models actually send, and they are converted.
        Anything that is not unambiguously the declared type is refused.
        """
        known = {parameter.name for parameter in tool.parameters}
        for parameter in tool.parameters:
            if parameter.required and parameter.name not in arguments:
                raise ToolInputError(f"{tool.name!r} requires {parameter.name!r}")
        # Unknown arguments are refused rather than ignored: a silently dropped
        # argument is how a caller ends up believing it constrained something
        # it did not.
        if unexpected := set(arguments) - known:
            raise ToolInputError(
                f"{tool.name!r} got unexpected arguments: "
                f"{', '.join(sorted(unexpected))}"
            )
        clean = dict(arguments)
        for parameter in tool.parameters:
            if parameter.name not in arguments or arguments[parameter.name] is None:
                continue
            value = _coerce(
                tool.name, parameter.name, parameter.type, arguments[parameter.name]
            )
            if parameter.enum and str(value) not in parameter.enum:
                raise ToolInputError(
                    f"{tool.name!r} {parameter.name!r} must be one of "
                    f"{', '.join(parameter.enum)}; got {value!r}"
                )
            clean[parameter.name] = value
        return clean

    def _require_confirmation(
        self, tool: Tool, arguments: Mapping[str, Any], confirmation: str | None
    ) -> None:
        fingerprint = _fingerprint(tool.name, arguments)
        self._expire()

        if confirmation is None:
            token = secrets.token_urlsafe(24)
            self._pending[token] = _Pending(
                token=token,
                tool=tool.name,
                fingerprint=fingerprint,
                issued_at=self._now(),
            )
            summary = self.summarise(tool, arguments)
            log.warning("confirmation required for %s: %s", tool.name, summary)
            raise ConfirmationRequiredError(
                f"{tool.name!r} needs confirmation before it runs",
                token=token,
                summary=summary,
            )

        pending = self._pending.get(confirmation)
        if pending is None:
            raise ToolPermissionError(
                "confirmation token is unknown, already used, or expired"
            )
        if pending.tool != tool.name or pending.fingerprint != fingerprint:
            # The token was real but issued for something else. Do NOT consume
            # it: a mismatched attempt must not invalidate a confirmation the
            # user legitimately granted, or one wrong call - accidental or
            # hostile - becomes a denial of service against the real one.
            raise ToolPermissionError("confirmation token does not match this call")
        # Consumed only on success. That is what makes it single-use without
        # making it fragile.
        del self._pending[confirmation]

    def revoke(self, token: str) -> bool:
        """Destroy a confirmation nobody is going to say yes to.

        A token is the *whole* of the permission to make one write: `execute`
        consults it, the fingerprint it was issued against, and nothing else.
        It never looks at a run, a proposal or a record. So a refusal that only
        writes "rejected" into a record leaves the write executable by anything
        still holding the token - and the record then says it did not happen,
        which is worse than saying nothing.

        `Orchestrator.cancel` names this trap exactly - *"approving one later
        would act on a decision the person already reversed"* - and closed the
        record half of it. This is the other half.

        Returns whether there was one to destroy, so a caller can tell a
        refusal it acted on from a token that had already expired or been
        spent. Both are fine outcomes; only the caller knows which it expected.
        """
        return self._pending.pop(token, None) is not None

    def answerable_for(self, token: str) -> float | None:
        """Seconds left to answer this confirmation, or `None` if it is gone.

        `None` covers two different situations that look identical to somebody
        holding a stale page, and both matter: the token expired, or the backend
        restarted. Pending confirmations live in memory, so a restart discards
        every one of them - no lifetime setting changes that, and a console
        showing a deadline computed by arithmetic would be confidently wrong
        after one. Asking here is the only truthful answer.
        """
        self._expire()
        pending = self._pending.get(token)
        if pending is None:
            return None
        return max(0.0, pending.issued_at + self._ttl - self._now())

    def _expire(self) -> None:
        cutoff = self._now() - self._ttl
        for token, pending in list(self._pending.items()):
            if pending.issued_at < cutoff:
                del self._pending[token]

    @staticmethod
    def summarise(tool: Tool, arguments: Mapping[str, Any]) -> str:
        """A human-readable description of what is about to happen.

        Shown before confirmation, so the person approving is approving a
        specific action rather than a category of action.
        """
        if not arguments:
            return f"Run {tool.name}: {tool.description}"
        rendered = ", ".join(
            f"{key}={value!r}" for key, value in sorted(arguments.items())
        )
        summary = f"Run {tool.name} with {rendered}. {tool.description}"

        # Say where it actually lands, and say when it cannot land at all.
        #
        # A model proposing `path='packing.md'` means the backend's working
        # directory, and somebody reading "packing.md" would approve a write
        # they cannot locate. Worse, that path is usually outside the allowed
        # roots, so the write is refused after being approved - which spends a
        # person's decision on something that was never going to happen.
        # Specific is the whole requirement here.
        key = getattr(tool, "target", None)
        resolve = getattr(tool, "resolve_target", None)
        if not key or not callable(resolve) or arguments.get(key) is None:
            return summary
        try:
            landed = str(resolve(arguments))
        except KaiError as exc:
            return f"{summary} THIS WILL BE REFUSED: {exc}"
        except Exception:  # noqa: BLE001 - a summary must never be the thing that raises
            return summary
        if landed != str(arguments[key]):
            summary = f"{summary} This resolves to {landed}."
        return summary


def build_manager(
    config: Config | ToolsConfig, tools=None, governor=None
) -> ToolManager:
    section = config.tools if isinstance(config, Config) else config
    if tools is None:
        from kai.tools.builtin import builtin_tools

        tools = builtin_tools(section)
    return ToolManager(
        section,
        tuple(tools),
        # Read from configuration since Phase 6. The refusal has always said
        # "add it to KAI_TOOLS_DANGEROUS"; until now nothing read that.
        dangerous_allowlist=frozenset(getattr(section, "dangerous", ())),
        governor=governor,
    )


_TRUE = frozenset({"true", "yes", "1"})
_FALSE = frozenset({"false", "no", "0"})


def _coerce(tool: str, name: str, kind: str, value: Any) -> Any:
    """One argument as its declared type, or a refusal that says why."""

    def refuse() -> ToolInputError:
        return ToolInputError(f"{tool!r} {name!r} must be {kind}; got {value!r}")

    if kind == "string":
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            raise refuse()
        return str(value)
    if kind == "integer":
        if isinstance(value, bool):
            raise refuse()
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return int(value.strip())
        raise refuse()
    if kind == "number":
        if isinstance(value, bool):
            raise refuse()
        if isinstance(value, int | float):
            return value
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                raise refuse() from None
        raise refuse()
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in _TRUE | _FALSE:
            return value.strip().lower() in _TRUE
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        raise refuse()
    return value
