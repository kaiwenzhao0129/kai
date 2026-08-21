"""Configuration loading.

Configuration comes from environment variables, optionally seeded by a `.env`
file at the project root. Real values never live in code, and `.env` is
gitignored — commit `.env.example` with empty values instead.

Precedence, highest first:

1. the actual process environment
2. `.env` at the project root
3. the defaults in `Config`
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kai.errors import ConfigError

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
ENV_FILE: Final[Path] = PROJECT_ROOT / ".env"

VALID_ENVS: Final[frozenset[str]] = frozenset({"development", "production"})
VALID_LOG_LEVELS: Final[frozenset[str]] = frozenset(
    {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
)


def parse_env_file(path: Path = ENV_FILE) -> dict[str, str]:
    """Parse a minimal `KEY=value` file. Missing file yields an empty mapping.

    Deliberately not `python-dotenv`: this is a dozen lines of stdlib, and the
    foundation carries no runtime dependencies. Blank lines and `#` comments are
    skipped; surrounding quotes are stripped.
    """
    values: dict[str, str] = {}
    if not path.is_file():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator:
            continue
        key = key.strip()
        if key:
            values[key] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True, slots=True)
class Config:
    """Resolved settings. Immutable — load once, pass it down."""

    env: str
    log_level: str
    log_file: Path | None
    data_dir: Path

    @property
    def is_development(self) -> bool:
        return self.env == "development"


def load_config(
    environ: Mapping[str, str] | None = None,
    env_file: Path = ENV_FILE,
) -> Config:
    """Build a `Config`, raising `ConfigError` on invalid values.

    `environ` and `env_file` are injectable so tests never touch the real
    process environment or the developer's actual `.env`.
    """
    environ = os.environ if environ is None else environ
    file_values = parse_env_file(env_file)

    def get(key: str, default: str) -> str:
        # An empty value is treated as absent, so `.env.example` can ship keys
        # with empty values without overriding real defaults.
        return environ.get(key) or file_values.get(key) or default

    env = get("KAI_ENV", "development").lower()
    if env not in VALID_ENVS:
        raise ConfigError(f"KAI_ENV must be one of {sorted(VALID_ENVS)}, got {env!r}")

    log_level = get("KAI_LOG_LEVEL", "INFO").upper()
    if log_level not in VALID_LOG_LEVELS:
        raise ConfigError(
            f"KAI_LOG_LEVEL must be one of {sorted(VALID_LOG_LEVELS)}, "
            f"got {log_level!r}"
        )

    raw_log_file = get("KAI_LOG_FILE", "")
    log_file = Path(raw_log_file).expanduser() if raw_log_file else None

    data_dir = Path(get("KAI_DATA_DIR", str(PROJECT_ROOT / "data"))).expanduser()

    return Config(
        env=env,
        log_level=log_level,
        log_file=log_file,
        data_dir=data_dir,
    )
