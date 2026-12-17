from fundscope.config import PROJECT_ROOT, get_settings


def test_default_data_dir_is_inside_project(monkeypatch):
    monkeypatch.delenv("FUNDSCOPE_DATA_DIR", raising=False)
    settings = get_settings()
    assert settings.data_dir == PROJECT_ROOT / "data"
    assert settings.warehouse_path.name == "fundscope.duckdb"


def test_env_var_moves_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("FUNDSCOPE_DATA_DIR", str(tmp_path))
    settings = get_settings()
    assert settings.data_dir == tmp_path.resolve()
    assert settings.raw_dir == tmp_path.resolve() / "raw"


def test_project_root_holds_pyproject():
    assert (PROJECT_ROOT / "pyproject.toml").is_file()
