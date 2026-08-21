from pathlib import Path

import pytest

from kai.config import Config, load_config, parse_env_file
from kai.errors import ConfigError


def test_defaults_when_environment_is_empty(tmp_path: Path) -> None:
    config = load_config(environ={}, env_file=tmp_path / "missing.env")
    assert config.env == "development"
    assert config.log_level == "INFO"
    assert config.log_file is None
    assert config.is_development


def test_environment_overrides_defaults(tmp_path: Path) -> None:
    config = load_config(
        environ={"KAI_ENV": "production", "KAI_LOG_LEVEL": "debug"},
        env_file=tmp_path / "missing.env",
    )
    assert config.env == "production"
    assert config.log_level == "DEBUG"
    assert not config.is_development


def test_environment_wins_over_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("KAI_LOG_LEVEL=ERROR\n", encoding="utf-8")
    config = load_config(environ={"KAI_LOG_LEVEL": "WARNING"}, env_file=env_file)
    assert config.log_level == "WARNING"


def test_env_file_used_when_environment_is_absent(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("KAI_LOG_LEVEL=ERROR\n", encoding="utf-8")
    config = load_config(environ={}, env_file=env_file)
    assert config.log_level == "ERROR"


def test_empty_value_is_treated_as_absent(tmp_path: Path) -> None:
    """.env.example ships keys with empty values; they must not win."""
    env_file = tmp_path / ".env"
    env_file.write_text("KAI_LOG_LEVEL=\n", encoding="utf-8")
    config = load_config(environ={}, env_file=env_file)
    assert config.log_level == "INFO"


@pytest.mark.parametrize(
    ("environ", "fragment"),
    [
        ({"KAI_ENV": "staging"}, "KAI_ENV"),
        ({"KAI_LOG_LEVEL": "LOUD"}, "KAI_LOG_LEVEL"),
    ],
)
def test_invalid_values_raise(
    tmp_path: Path, environ: dict[str, str], fragment: str
) -> None:
    with pytest.raises(ConfigError, match=fragment):
        load_config(environ=environ, env_file=tmp_path / "missing.env")


def test_config_is_immutable(tmp_path: Path) -> None:
    config = load_config(environ={}, env_file=tmp_path / "missing.env")
    with pytest.raises(AttributeError):
        config.env = "production"  # type: ignore[misc]


def test_parse_env_file_handles_comments_quotes_and_junk(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n# a comment\nA=1\nB=\"quoted\"\nC='single'\nnot-a-pair\n",
        encoding="utf-8",
    )
    assert parse_env_file(env_file) == {"A": "1", "B": "quoted", "C": "single"}


def test_parse_env_file_missing_returns_empty(tmp_path: Path) -> None:
    assert parse_env_file(tmp_path / "nope.env") == {}


def test_config_type() -> None:
    assert Config.__dataclass_fields__.keys() >= {"env", "log_level", "data_dir"}
