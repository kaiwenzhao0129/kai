import pytest

from kai.config import load_config
from kai.errors import ConfigError


def test_backend_defaults_to_loopback() -> None:
    """No authentication exists, so the default must not be routable."""
    backend = load_config(environ={}).backend
    assert backend.host == "127.0.0.1"
    assert backend.url == "http://127.0.0.1:8765"


def test_backend_can_be_overridden() -> None:
    backend = load_config(
        environ={
            "KAI_BACKEND_HOST": "0.0.0.0",
            "KAI_BACKEND_PORT": "9000",
            "KAI_AUTH_TOKEN": "x" * 32,
        }
    ).backend
    assert backend.host == "0.0.0.0"
    assert backend.port == 9000


@pytest.mark.parametrize("port", ["abc", "0", "70000", "-1"])
def test_invalid_port_rejected(port: str) -> None:
    with pytest.raises(ConfigError, match="KAI_BACKEND_PORT"):
        load_config(environ={"KAI_BACKEND_PORT": port})
