"""Logging setup.

One place configures logging: the application entry point. Modules only ever do
`logger = logging.getLogger(__name__)` and log — they never add handlers, never
set levels, and never call `basicConfig`. That keeps output consistent and stops
duplicate lines when modules are imported in different orders.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from kai.config import Config

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


def configure_logging(config: Config, *, force: bool = False) -> logging.Logger:
    """Configure the root logger from `config`. Idempotent.

    Repeated calls are a no-op unless `force=True`, so importing a module twice
    cannot double up handlers and print everything twice.
    """
    global _configured
    root = logging.getLogger()

    if _configured and not force:
        return root

    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = logging.Formatter(fmt=LOG_FORMAT, datefmt=DATE_FORMAT)

    stream_handler = logging.StreamHandler(stream=sys.stderr)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    if config.log_file is not None:
        _ensure_parent(config.log_file)
        file_handler = logging.FileHandler(config.log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    root.setLevel(config.log_level)
    _configured = True
    return root


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def get_logger(name: str) -> logging.Logger:
    """Convenience wrapper so modules do not import `logging` directly."""
    return logging.getLogger(name)
