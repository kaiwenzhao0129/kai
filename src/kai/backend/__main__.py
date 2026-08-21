"""Serve the backend: `kai-backend` or `python -m kai.backend`."""

from __future__ import annotations

import sys

import uvicorn

from kai.backend.app import create_app
from kai.config import load_config
from kai.errors import KaiError
from kai.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    del argv

    try:
        config = load_config()
    except KaiError as exc:
        print(f"kai-backend: configuration error: {exc}", file=sys.stderr)
        return 2

    configure_logging(config)
    log = get_logger(__name__)

    if config.backend.host not in ("127.0.0.1", "localhost", "::1"):
        log.warning(
            "backend is bound to %s, which is reachable from the network. "
            "It has no authentication - anything that can reach it can use "
            "the model.",
            config.backend.host,
        )

    log.info("docs at %s/docs", config.backend.url)
    uvicorn.run(
        create_app(config),
        host=config.backend.host,
        port=config.backend.port,
        log_config=None,  # keep Kai's logging, do not let uvicorn reconfigure
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
