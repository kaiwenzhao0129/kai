import logging
from pathlib import Path

from kai.config import load_config
from kai.logging import configure_logging, get_logger


def _config(tmp_path: Path, **environ: str):
    return load_config(environ=environ, env_file=tmp_path / "missing.env")


def test_configure_logging_sets_level(tmp_path: Path) -> None:
    root = configure_logging(_config(tmp_path, KAI_LOG_LEVEL="WARNING"), force=True)
    assert root.level == logging.WARNING


def test_configure_logging_is_idempotent(tmp_path: Path) -> None:
    config = _config(tmp_path)
    first = configure_logging(config, force=True)
    handler_count = len(first.handlers)
    configure_logging(config)
    configure_logging(config)
    assert len(logging.getLogger().handlers) == handler_count


def test_log_file_is_created(tmp_path: Path) -> None:
    log_file = tmp_path / "nested" / "kai.log"
    config = _config(tmp_path, KAI_LOG_FILE=str(log_file))
    configure_logging(config, force=True)
    get_logger("kai.test").warning("hello")
    logging.shutdown()
    assert log_file.is_file()
    assert "hello" in log_file.read_text(encoding="utf-8")
