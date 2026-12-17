"""TER ingest against a throwaway local git repo standing in for the tracker."""

import os
import shutil
import subprocess
from datetime import datetime, timezone

import pyarrow.parquet as pq
import pytest

from fundscope.config import Settings
from fundscope.ingest import ter

V1 = (
    '"Scheme Name","Regular Plan - Base TER (%)","Regular Plan - GST (%)",'
    '"Regular Plan - Total TER (%)","Direct Plan - Base TER (%)","Direct Plan - GST (%)",'
    '"Direct Plan - Total TER (%)"\n'
    '"Alpha Flexi Cap Fund",1.5,0.27,1.77,0.5,0.09,0.59\n'
    '"Beta Liquid Fund",0.2,0.04,0.24,,,\n'
)
V2 = (
    '"NSDL Scheme Code","Scheme Name","Regular Plan - Base Expense Ratio (BER) (%)",'
    '"Regular Plan - Total TER (%)","Direct Plan - Base Expense Ratio (BER) (%)",'
    '"Direct Plan - Total TER (%)"\n'
    '"ALP/O/E/FCF/20/01/0001","Alpha Flexi Cap Fund",1.4,1.9,0.45,0.7\n'
)


def test_parse_both_layouts():
    layout, rows = ter.parse_ter_csv(V1)
    assert layout == "v1" and len(rows) == 2
    assert rows[0]["regular_total"] == 1.77 and rows[0]["direct_base"] == 0.5
    assert rows[1]["direct_total"] is None and rows[1]["nsdl_scheme_code"] is None
    layout, rows = ter.parse_ter_csv(V2)
    assert layout == "v2" and rows[0]["nsdl_scheme_code"] == "ALP/O/E/FCF/20/01/0001"
    assert rows[0]["regular_base"] == 1.4 and rows[0]["direct_total"] == 0.7


def test_parse_rejects_unknown_layout():
    with pytest.raises(ValueError):
        ter.parse_ter_csv('"Scheme Name","Something Else"\n"X",1\n')


def test_monthly_commits_keeps_last_of_each_month():
    log = (
        "c3 2024-02-01T01:00:00+05:30\nc2 2024-01-31T10:00:00+00:00\nc1 2024-01-02T10:00:00+00:00\n"
    )
    got = ter.monthly_commits(log)
    # 1 Feb 01:00 IST is 31 Jan 19:30 UTC, so c3 is January's last commit
    assert list(got) == ["2024-01"] and got["2024-01"][0] == "c3"


@pytest.fixture
def fake_tracker(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    src = tmp_path / "tracker"
    src.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}  # fmt: skip

    def git(*args, when=None):
        e = {**env, **({"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else {})}
        subprocess.run(["git", *args], cwd=src, check=True, capture_output=True, env=e)

    git("init", "-q", "-b", "main")
    for text, when in [
        (V1, "2026-03-10T10:00:00+00:00"),
        (V1.replace("1.77", "1.80"), "2026-03-20T10:00:00+00:00"),
        (V2, "2026-04-05T10:00:00+00:00"),
    ]:
        (src / "data.csv").write_text(text)
        git("add", "data.csv")
        git("commit", "-q", "-m", "update", when=when)
    return src, git


def test_run_end_to_end(tmp_path, monkeypatch, fake_tracker):
    src, git = fake_tracker
    monkeypatch.setattr(ter, "TER_TRACKER_GIT_URL", str(src))
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")

    m = ter.run(settings)
    assert (m["months"], m["first_month"], m["layout_change"]) == (2, "2026-03", "2026-04")
    rows = pq.read_table(settings.raw_dir / "ter" / ter.OUTPUT_FILE).to_pylist()
    march = [r for r in rows if r["month"] == "2026-03"]
    assert len(march) == 2 and march[0]["regular_total"] == 1.80  # last version of March
    assert rows[-1]["as_of"] == datetime(2026, 4, 5, 10, tzinfo=timezone.utc)

    assert ter.run(settings) == m  # nothing new: skipped

    (src / "data.csv").write_text(V2.replace("0.7", "0.65"))
    git("commit", "-qam", "more", when="2026-05-02T10:00:00+00:00")
    assert ter.run(settings)["months"] == 3  # fetch picks up the new commit
