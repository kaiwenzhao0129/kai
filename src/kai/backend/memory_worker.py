"""Background consolidation and its live status stream."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

from kai.backend.nightly import distil_settled, distilling_brain


class ConsolidationStatus:
    """Thread-safe status fan-out for the scheduler and live UI clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._run_lock = threading.Lock()
        self._value: dict[str, Any] = {
            "active": False,
            "phase": "idle",
            "started_at": None,
            "finished_at": None,
            "conversations": 0,
            "message": "waiting for the quiet period",
        }
        self._subscribers: set[
            tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]
        ] = set()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._value)

    @property
    def running(self) -> bool:
        return self._run_lock.locked()

    def update(self, **values: Any) -> None:
        with self._lock:
            self._value.update(values)
            current = dict(self._value)
            subscribers = list(self._subscribers)
        for loop, queue in subscribers:
            loop.call_soon_threadsafe(_offer, queue, current)

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=8)
        entry = (loop, queue)
        with self._lock:
            self._subscribers.add(entry)
            current = dict(self._value)
        try:
            yield current
            while True:
                yield await queue.get()
        finally:
            with self._lock:
                self._subscribers.discard(entry)


def _offer(queue: asyncio.Queue[dict[str, Any]], value: dict[str, Any]) -> None:
    try:
        queue.put_nowait(value)
    except asyncio.QueueFull:
        with contextlib.suppress(asyncio.QueueEmpty):
            queue.get_nowait()
        # A subscriber can disappear between the queue read and this write.
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(value)


def consolidate(*, arguments: Any, context: Any, default_limit: int) -> str:
    """Consolidate eligible conversations on the scheduler's daemon thread."""
    status = context.parts.get("consolidation_status")
    run_lock = getattr(status, "_run_lock", None)
    if run_lock is not None and not run_lock.acquire(blocking=False):
        return "memory consolidation is already running"
    if status is not None:
        status.update(
            active=True,
            phase="checking",
            started_at=datetime.now(UTC).isoformat(),
            finished_at=None,
            conversations=0,
            message="checking for conversations ready to consolidate",
        )
    try:
        result, count = _consolidate(
            arguments=arguments,
            context=context,
            default_limit=default_limit,
            status=status,
        )
    except Exception as exc:
        if status is not None:
            status.update(
                active=False,
                phase="failed",
                finished_at=datetime.now(UTC).isoformat(),
                message=f"consolidation failed: {type(exc).__name__}",
            )
        raise
    else:
        if status is not None:
            status.update(
                active=False,
                phase="complete" if count else "idle",
                finished_at=datetime.now(UTC).isoformat(),
                conversations=count,
                message=result,
            )
        return result
    finally:
        if run_lock is not None:
            run_lock.release()


def _consolidate(
    *, arguments: Any, context: Any, default_limit: int, status: Any
) -> tuple[str, int]:
    memory = context.need("memory")
    full_config = context.need("config")
    config = full_config.memory
    quiet_minutes = float(
        arguments.get("quiet_minutes", config.consolidate_quiet_minutes)
    )
    last_activity = memory.last_activity()
    if last_activity is not None:
        idle_minutes = (datetime.now(UTC) - last_activity).total_seconds() / 60
        if idle_minutes < quiet_minutes:
            return (
                f"not now: the last turn was {idle_minutes:.1f} min ago "
                f"(quiet is {quiet_minutes:g})",
                0,
            )

    brain, interface = distilling_brain(
        full_config,
        context.need("brain"),
        context.parts.get("interface"),
        context.parts.get("brains"),
    )
    # A turn may arrive while model selection is being prepared; stand aside
    # before starting any summarisation work in that case.
    latest = memory.last_activity()
    if latest is not None:
        idle_minutes = (datetime.now(UTC) - latest).total_seconds() / 60
        if idle_minutes < quiet_minutes:
            return f"not now: conversation resumed ({idle_minutes:.1f} min idle)", 0

    if status is not None:
        status.update(phase="indexing", message="indexing settled episodic turns")
    indexed = memory.index_turns(
        limit=int(arguments.get("index_limit", 256)),
        before=datetime.now(UTC) - timedelta(minutes=config.distil_idle_minutes),
    )
    if status is not None:
        status.update(phase="distilling", message="consolidating settled conversations")
    done = distil_settled(
        config,
        memory=memory,
        brain=brain,
        interface=interface,
        knowledge=context.parts.get("knowledge"),
        limit=int(arguments.get("limit", default_limit)),
    )
    return (
        f"indexed {indexed} turns; distilled {done} conversation"
        f"{'' if done == 1 else 's'}"
    ), done
