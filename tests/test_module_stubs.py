import importlib

import pytest

from kai.__main__ import IMPLEMENTED, PENDING
from kai.errors import KaiError, ModuleNotReadyError


@pytest.mark.parametrize("name", PENDING)
def test_stub_raises_a_kai_error(name: str) -> None:
    module = importlib.import_module(f"kai.{name}")
    error = module.not_ready()
    assert isinstance(error, ModuleNotReadyError)
    assert isinstance(error, KaiError)
    assert name in str(error)


@pytest.mark.parametrize("name", IMPLEMENTED)
def test_implemented_modules_have_no_stub_left(name: str) -> None:
    """Catches a module listed as implemented that is still a stub."""
    module = importlib.import_module(f"kai.{name}")
    assert not hasattr(module, "not_ready")
    assert name == module.NAME
