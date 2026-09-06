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

## Threads, and what changed in Module 26

`ContextVar` values do not propagate into a bare `ThreadPoolExecutor` worker: a
new thread starts with an empty context, so a trace read *inside* one used to
come back empty. `Governor.run` worked around that by reading the trace in the
calling thread before submitting.

Since Module 26 the governor submits `contextvars.copy_context().run(work)`
instead, so the caller's context - the trace, and the conversation a plan is
attributed to - does follow the tool into its worker. The workaround in
`Governor.run` is kept anyway: reading the trace before submitting is still
correct, costs nothing, and does not depend on a caller remembering to copy.

The general rule stands for anything *else* that runs work in a thread: copy the
context, or read what you need before you submit. A value that silently reverts
to its default across a thread boundary is the worst kind of bug, because the
work still succeeds and simply records the wrong thing - which is exactly how
this was found, by a test that asserted a plan knew which conversation it came
from.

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
