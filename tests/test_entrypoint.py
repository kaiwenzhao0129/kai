from kai.__main__ import MODULES, main


def test_main_returns_zero(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("KAI_ENV", raising=False)
    monkeypatch.setenv("KAI_DATA_DIR", str(tmp_path / "data"))
    assert main([]) == 0


def test_main_reports_config_error_without_traceback(monkeypatch, capsys) -> None:
    monkeypatch.setenv("KAI_ENV", "not-a-real-env")
    assert main([]) == 2
    assert "configuration error" in capsys.readouterr().err


def test_every_module_package_is_listed(monkeypatch) -> None:
    import importlib

    for name in MODULES:
        module = importlib.import_module(f"kai.{name}")
        assert name == module.NAME
        assert module.SPEC.startswith("specs/")
