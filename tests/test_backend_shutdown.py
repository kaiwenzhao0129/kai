"""A restart with a page open must not wait out systemd's stop timeout."""

from __future__ import annotations

from kai.backend import __main__ as entry


def test_open_streams_do_not_hold_a_stop_hostage(monkeypatch) -> None:
    seen: dict = {}
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kw: seen.update(kw))
    monkeypatch.setattr(entry, "create_app", lambda config: object())
    assert entry.main([]) == 0
    # Far inside systemd's 90 s TimeoutStopSec, so shutdown runs, not SIGKILL.
    assert 0 < seen["timeout_graceful_shutdown"] <= 10
