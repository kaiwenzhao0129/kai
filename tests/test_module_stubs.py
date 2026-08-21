import importlib

import pytest

from kai.__main__ import MODULES
from kai.errors import KaiError, ModuleNotReadyError


@pytest.mark.parametrize("name", MODULES)
def test_stub_raises_a_kai_error(name: str) -> None:
    module = importlib.import_module(f"kai.{name}")
    error = module.not_ready()
    assert isinstance(error, ModuleNotReadyError)
    assert isinstance(error, KaiError)
    assert name in str(error)
