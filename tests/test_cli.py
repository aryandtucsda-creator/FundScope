import pytest

from fundscope import __version__
from fundscope.cli import main


def test_help_lists_every_command(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    for command in ("info", "ingest", "build", "export", "all"):
        assert command in out


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out


def test_info_runs(capsys):
    assert main(["info"]) == 0
    assert "FundScope" in capsys.readouterr().out


def test_all_runs_every_stage_in_order(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("FUNDSCOPE_DATA_DIR", str(tmp_path))
    caplog.set_level("INFO")
    assert main(["all"]) == 0
    stages = [r.getMessage() for r in caplog.records if r.getMessage().startswith("==")]
    assert stages == ["== ingest ==", "== build ==", "== export =="]
    assert (tmp_path / "raw").is_dir()


def test_unknown_command_fails():
    with pytest.raises(SystemExit) as exit_info:
        main(["fly"])
    assert exit_info.value.code == 2
