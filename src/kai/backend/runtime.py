"""What keeps Kai alive as a system: build order, teardown, and state.

Twenty modules that each work do not add up to something that runs. What was
missing was not a framework - it was the three things `create_app`'s lifespan
got wrong, and this holds the answers to those three and nothing else.

**It does not know what any component is for.** No routing between them, no
message passing, no restarting. It builds in order, tears down in reverse, and
says what state things are in. A runtime that restarted a failed component would
be a runtime that could hide a failure it is supposed to report, and the thing
that restarts Kai is systemd, which already does it properly.

## Ownership is recorded once

*"The caller injected this, so the caller closes it"* used to be written twice,
about a hundred lines apart - once at construction and again at shutdown. The
two lists agreed, and keeping them agreeing was a thing a person had to do every
time a module was added.

Here it is decided at the moment of registration: an injected component is
registered with no teardown at all, so there is no second place to forget.

## A failed startup must leave nothing open

Teardown used to live after `yield`, so a module raising partway through
construction meant the `yield` was never reached, the teardown never ran, and
every store opened before the failure stayed open. A full disk or a bad path in
`.env` is an ordinary way to arrive there, not an exotic one.

So building goes through `own`, and `own` tears down what already exists before
letting the error out. The error that propagates is the original one: what went
wrong is more useful than what went wrong while cleaning up after it.

## Stopping tries everything, and admits what failed

Teardown was a straight-line sequence of ten `close()` calls with nothing around
them, so the first one to raise abandoned the other nine. That is exactly
backwards: a store that fails to close is the case where the rest most need
closing.

`stop` therefore attempts every teardown and collects the failures - but it does
not swallow them. A shutdown where three stores failed to close and nothing said
so is how a corrupt database gets found a week later by somebody else.

Specification: `specs/23-runtime.md`
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from kai.logging import get_logger

log = get_logger(__name__)

T = TypeVar("T")

__all__ = ["Component", "ComponentState", "Runtime"]


@dataclass(frozen=True, slots=True)
class Component:
    """One thing the runtime holds."""

    name: str
    value: object
    close: Callable[[], None] | None
    """How to tear it down, or `None` when it is not ours to tear down."""

    check: Callable[[], bool] | None = None
    """Whether it is still working, if that is a question with an answer.

    Most components have no such question - a store is open until it is closed,
    and closing it is the runtime's own doing. Background workers do: a thread
    can die without anybody finding out, which is the state `/health` exists to
    make visible.
    """

    @property
    def owned(self) -> bool:
        return self.close is not None

    def healthy(self) -> bool:
        """Never raises. A check that throws is a failing check, not an error:
        the caller is a health endpoint and has nowhere to put an exception."""
        if self.check is None:
            return True
        try:
            return bool(self.check())
        except Exception:  # noqa: BLE001 - see the docstring
            log.exception(
                "health check for %s raised; reporting it as failing", self.name
            )
            return False


@dataclass(frozen=True, slots=True)
class ComponentState:
    """What a component looks like from outside. Cheap to produce, by design -
    `/health` is polled by a supervisor and must not do work."""

    name: str
    ok: bool
    owned: bool


class Runtime:
    """Builds components in order, tears them down in reverse, reports state."""

    def __init__(self) -> None:
        self._components: list[Component] = []

    # -- building ----------------------------------------------------------

    def own(
        self,
        name: str,
        injected: T | None,
        build: Callable[[], T],
        *,
        closer: str | Callable[[object], None] | None = "close",
        check: Callable[[], bool] | None = None,
    ) -> T:
        """Register a component, building it only if one was not supplied.

        The whole ownership rule lives in this method: something handed in is
        held and never closed, something built here is closed on the way out.
        Callers state it once, where the component appears, and nowhere else.

        If `build` raises, everything registered so far is torn down before the
        exception is allowed out - so a startup that fails leaves nothing open.
        """
        if injected is not None:
            self._components.append(Component(name, injected, close=None, check=check))
            return injected

        try:
            value = build()
        except BaseException:
            # Ordering matters: tear down, then re-raise the original. A bare
            # `raise` keeps the traceback that says what actually went wrong,
            # rather than replacing it with whatever cleanup hit on the way.
            failures = self.stop()
            if failures:
                log.error(
                    "startup failed and %d component(s) also failed to close: %s",
                    len(failures),
                    ", ".join(name for name, _ in failures),
                )
            raise

        self._components.append(
            Component(name, value, close=_closer_for(value, closer), check=check)
        )
        return value

    def hold(
        self,
        name: str,
        value: T,
        *,
        close: Callable[[], None] | None = None,
        check: Callable[[], bool] | None = None,
    ) -> T:
        """Register something already built, with an explicit teardown or none.

        For the components that are not stores: a background worker whose
        teardown is `shutdown()` rather than `close()`, or a composed object
        that owns nothing and only needs to be visible to `/health`.
        """
        self._components.append(Component(name, value, close=close, check=check))
        return value

    # -- stopping ----------------------------------------------------------

    def stop(self) -> list[tuple[str, Exception]]:
        """Tear everything down, in reverse, and report what would not go.

        Reverse order because construction order is dependency order: the
        scheduler is built after the stores it queries, so it has to stop before
        they close - which is the bug that surfaces as
        `Cannot operate on a closed database` from a daemon thread, sometimes,
        on CI.
        """
        failures: list[tuple[str, Exception]] = []
        for component in reversed(self._components):
            if component.close is None:
                continue
            try:
                component.close()
            except Exception as exc:  # noqa: BLE001 - the next one still runs
                failures.append((component.name, exc))
                log.exception("could not close %s; continuing", component.name)
        self._components.clear()
        return failures

    # -- reporting ---------------------------------------------------------

    def state(self) -> list[ComponentState]:
        return [
            ComponentState(name=c.name, ok=c.healthy(), owned=c.owned)
            for c in self._components
        ]

    def failing(self) -> list[str]:
        """The components that are not working. Empty is the healthy answer."""
        return [c.name for c in self._components if not c.healthy()]

    def __contains__(self, name: str) -> bool:
        return any(c.name == name for c in self._components)

    def __len__(self) -> int:
        return len(self._components)


def _closer_for(
    value: object, closer: str | Callable[[object], None] | None
) -> Callable[[], None] | None:
    """Resolve how to tear a component down.

    A method name by default, because nine of the ten stores spell it `close`
    and naming it at every call site would be noise that can disagree with
    itself. `None` for the components that have no teardown, which is most of
    the ones that are not stores.
    """
    if closer is None:
        return None
    if callable(closer):
        return lambda: closer(value)
    method = getattr(value, closer, None)
    return method if callable(method) else None
