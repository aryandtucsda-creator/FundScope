import pytest

from fundscope import __version__, cli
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


def test_all_runs_every_stage_in_order(tmp_path, monkeypatch):
    monkeypatch.setenv("FUNDSCOPE_DATA_DIR", str(tmp_path))
    called = []
    for name in cli.STAGES:
        monkeypatch.setitem(cli.STAGES, name, lambda settings, name=name: called.append(name))
    assert main(["all"]) == 0
    assert called == ["ingest", "build", "export"]
    assert (tmp_path / "raw").is_dir()


def test_ingest_passes_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("FUNDSCOPE_DATA_DIR", str(tmp_path))
    seen = {}
    monkeypatch.setattr(cli, "run_ingest", lambda settings, **kw: seen.update(kw))
    assert main(["ingest", "--force", "--keep-db"]) == 0
    assert seen == {"force": True, "keep_db": True, "only": None}
    assert main(["ingest", "--only", "amfi"]) == 0
    assert seen["only"] == "amfi"


def test_ingest_rejects_unknown_step():
    with pytest.raises(SystemExit) as exit_info:
        main(["ingest", "--only", "stocks"])
    assert exit_info.value.code == 2


def test_unknown_command_fails():
    with pytest.raises(SystemExit) as exit_info:
        main(["fly"])
    assert exit_info.value.code == 2
