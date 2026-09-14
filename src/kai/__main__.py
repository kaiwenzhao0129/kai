"""Application entry point: `python -m kai`.

This deliberately does nothing intelligent. It loads configuration, configures
logging, reports what it found, and exits. Wiring real modules together is the
backend's job (`specs/02-backend.md`), not the entry point's.
"""

from __future__ import annotations

import sys

from kai import __version__
from kai.config import Config, load_config
from kai.errors import KaiError
from kai.logging import configure_logging, get_logger

# Kept explicit rather than detected at import time: a module moving from
# PENDING to IMPLEMENTED should be a visible line in a diff.
IMPLEMENTED = (
    "brain",
    "backend",
    "frontend",
    "memory",
    "tools",
    "personality",
    "planner",
    "orchestrator",
    "nodes",
    "router",
    "governance",
    "observability",
    "tasks",
    "skills",
    "knowledge",
    "events",
    "outbound",
    "vision",
    "speech",
    "diary",
    "companion",
)

PENDING: tuple[str, ...] = ()

MODULES = IMPLEMENTED + PENDING


def _report(config: Config) -> None:
    log = get_logger(__name__)
    log.info("Kai %s starting", __version__)
    log.info("environment: %s", config.env)
    log.info("log level:   %s", config.log_level)
    log.info("log file:    %s", config.log_file or "(stderr only)")
    log.info("data dir:    %s", config.data_dir)
    log.info("brain:       %s via %s", config.brain.model, config.brain.provider)
    log.info("backend:     %s (start with: kai-backend)", config.backend.url)
    log.info("desktop:     kai-desktop")
    log.info("memory:      %s", config.memory.path)
    log.info("tools:       %s", "ENABLED" if config.tools.enabled else "disabled")
    log.info(
        "diary:       %s",
        f"nightly at {config.diary.write_at:%H:%M}"
        if config.diary.enabled
        else "disabled",
    )
    log.info("implemented: %s", ", ".join(IMPLEMENTED))
    log.info("pending:     %s", ", ".join(PENDING))


def main(argv: list[str] | None = None) -> int:
    """Return a process exit code. Never raises for expected failures."""
    del argv  # no arguments yet; kept so the signature is stable

    try:
        config = load_config()
    except KaiError as exc:
        # Logging is not configured yet, so this must go straight to stderr.
        print(f"kai: configuration error: {exc}", file=sys.stderr)
        return 2

    configure_logging(config)
    _report(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
