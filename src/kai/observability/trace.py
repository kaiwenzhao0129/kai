"""One identifier that ties together everything done for one reason.

## Why a context variable rather than an argument

The join this module exists to provide has to reach code that never asked for
it. `ToolManager.execute` records an action; it has no idea which run wanted it,
and giving it one would mean a `trace` parameter on the tool manager, the agent
loop, every route, and eventually on `Tool.run` itself. That is a large change
to a lot of signatures for a value none of them use.

A `ContextVar` carries it out of band instead. Set it once at the boundary - a
request arriving, a run starting - and anything underneath can read it without
having been told.

## The one place it does not follow

`ContextVar` values do not propagate into `ThreadPoolExecutor` workers. The
governor runs tools in a pool, so a trace read *inside* a worker would come back
empty. That is why `Governor.run` reads the trace in the calling thread, before
submitting. Anything else running work in a thread must do the same.

Asyncio tasks do inherit it, which is what makes the FastAPI middleware work.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_trace: ContextVar[str | None] = ContextVar("kai_trace", default=None)


def new_id(prefix: str) -> str:
    """A short, sortable-enough, unmistakable id.

    Prefixed by what caused it - `run`, `chat`, `nightly` - because the first
    question about a trace in a log is always what kind of thing it was, and
    answering that without a join is worth eight characters.
    """
    return f"{prefix}:{secrets.token_hex(4)}"


def current() -> str | None:
    """The trace in force, or `None` outside any."""
    return _trace.get()


@contextmanager
def scope(trace_id: str) -> Iterator[str]:
    """Run a block under a trace, restoring whatever was there before.

    Nests honestly: an inner scope wins while it is open and the outer one
    resumes after. A run started from a request keeps its own id rather than
    inheriting the request's, because the run outlives the request.
    """
    token = _trace.set(trace_id)
    try:
        yield trace_id
    finally:
        _trace.reset(token)
