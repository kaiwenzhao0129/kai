"""Serve the backend: `kai-backend` or `python -m kai.backend`."""

from __future__ import annotations

import sys

import uvicorn

from kai.backend.app import create_app
from kai.config import load_config
from kai.errors import KaiError
from kai.logging import configure_logging, get_logger
from kai.net import prefer_ipv4

GRACEFUL_SHUTDOWN_S = 20
"""How long a stop waits for open connections before cancelling them.

Every open page holds `/device/stream` - a stream that never ends by itself - so
uvicorn's default, wait for them forever, meant a restart with the home page
open hung until systemd's 90 s stop timeout and was SIGKILLed, skipping the
lifespan shutdown that closes Kai's stores (measured 2026-09-29: 90 s, killed).
Twenty seconds lets a reply and the bounded persistence hook finish; the page's
feed reconnects on its own when the backend is back."""


def main(argv: list[str] | None = None) -> int:
    del argv

    try:
        config = load_config()
    except KaiError as exc:
        print(f"kai-backend: configuration error: {exc}", file=sys.stderr)
        return 2

    configure_logging(config)
    log = get_logger(__name__)
    if config.backend.prefer_ipv4:
        prefer_ipv4()

    # A routable bind without a token is refused in load_config(), so by the
    # time we get here the dangerous combination cannot exist. What remains
    # worth saying is what is actually on.
    if not config.backend.is_loopback:
        log.info("bound to %s with authentication", config.backend.host)
    if config.tools.enabled:
        log.warning("tools are ENABLED - this backend can act on the machine")

    log.info("docs at %s/docs", config.backend.url)
    uvicorn.run(
        create_app(config),
        host=config.backend.host,
        port=config.backend.port,
        log_config=None,  # keep Kai's logging, do not let uvicorn reconfigure
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
