"""Offline tests for the AMFI daily-report ingest, with small hand-written report files."""

import json
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq

from fundscope.config import Settings
from fundscope.ingest import amfi_daily as ad

OLD = (
    "Scheme Code;Scheme Name;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;"
    "Net Asset Value;Repurchase Price;Sale Price;Date\r\n"
    "\r\n"
    "Open Ended Schemes ( Income )\r\n"
    "\r\n"
    "\r\n"
    "ABN  AMRO Mutual Fund\r\n"
    "102652;ABN AMRO Monthly Income Plan-Regular Plan-Growth Option;;;13.1292;13.1;13.1;"
    "16-Jun-2008\r\n"
    "\r\n"
    "Close Ended Schemes(Income)\r\n"
    "HDFC Mutual Fund\r\n"
    "104578;HDFC FMP 1 Mth - Retail Dividend;INF179K01AA1;;#N/A;;;16-Jun-2008\r\n"
    "not-a-code;stray line;;;1;;;16-Jun-2008\r\n"
)
NEW = (
    "Scheme Code;Scheme Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;"
    "Net Asset Value;Date\r\n"
    "\r\n"
    "Open Ended Schemes ( Equity Schemes - Large Cap Fund )\r\n"
    "\r\n"
    "Axis Mutual Fund\r\n"
    "120465;Axis Large Cap Fund;Direct Plan;Growth;INF846K01DP8;;65.1;15-Dec-2026\r\n"
)


def test_parse_old_layout_tags_amc_and_section():
    t = ad.parse_daily(OLD, date(2008, 6, 16)).to_pylist()
    assert [r["scheme_code"] for r in t] == [102652, 104578]  # stray line skipped
    first, second = t
    assert first["amc"] == "ABN  AMRO Mutual Fund"
    assert (first["structure"], first["section"]) == ("Open", "Income")
    assert (second["structure"], second["section"], second["amc"]) == (
        "Close", "Income", "HDFC Mutual Fund",
    )  # fmt: skip
    assert second["nav"] == "#N/A"  # raw text kept as is
    assert first["plan"] is None and first["isin_growth_payout"] is None


def test_parse_new_layout_reads_plan_and_option():
    (row,) = ad.parse_daily(NEW, date(2026, 12, 15)).to_pylist()
    assert row["section"] == "Equity Schemes - Large Cap Fund"
    assert (row["plan"], row["option"]) == ("Direct Plan", "Growth")
    assert row["nav"] == "65.1" and row["snapshot_date"] == date(2026, 12, 15)


def test_parse_rejects_a_non_report():
    import pytest

    with pytest.raises(ValueError):
        ad.parse_daily("<html>no data</html>", date(2020, 1, 1))


def test_decode_falls_back_to_cp1252():
    assert ad.decode("Children’s".encode("cp1252")) == "Children’s"
    assert ad.decode("\ufeffScheme".encode()) == "Scheme"


def test_month_ends():
    days = [date(2024, 1, 30), date(2024, 1, 31), date(2024, 2, 28), date(2024, 2, 1)]
    assert ad.month_ends(days) == [date(2024, 1, 31), date(2024, 2, 28)]


def _nav(path, rows):
    pq.write_table(
        pa.table({"scheme_code": [r[0] for r in rows], "date": [r[1] for r in rows]}), path
    )


def test_missing_days_targets_unseen_schemes(tmp_path):
    nav = tmp_path / "nav.parquet"
    _nav(nav, [(1, "2024-01-05"), (1, "2024-01-31"), (2, "2024-02-03"), (2, "2024-02-07")])
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    available = [date(2024, 1, 5), date(2024, 1, 31), date(2024, 2, 3), date(2024, 2, 7)]
    # nothing fetched yet: each scheme's last NAV day
    assert ad.missing_days(nav, snaps, available) == [date(2024, 1, 31), date(2024, 2, 7)]
    # scheme 1 already seen: only scheme 2 remains; 'first' picks its first day
    pq.write_table(pa.table({"scheme_code": [1]}), snaps / "2024-01-31.parquet")
    assert ad.missing_days(nav, snaps, available, "first") == [date(2024, 2, 3)]


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.content = payload.encode() if isinstance(payload, str) else b""

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


class FakeSession:
    """Answers the tree listing and two daily files; counts file downloads."""

    def __init__(self, files):
        self.files, self.fetched, self.headers = files, [], {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, url, timeout=None):
        if "git/trees" in url:
            tree = [{"type": "blob", "path": p, "sha": f"sha-{p}", "size": len(t)}
                    for p, t in self.files.items()]  # fmt: skip
            tree.append({"type": "blob", "path": "README.md", "sha": "x", "size": 1})
            return FakeResponse({"truncated": False, "tree": tree})
        path = url.split("/main/", 1)[1]
        self.fetched.append(path)
        return FakeResponse(self.files[path])


def test_run_end_to_end_and_skips_unchanged(tmp_path, monkeypatch):
    files = {"data/2008/06/16.csv": OLD, "data/2026/12/15.csv": NEW}
    session = FakeSession(files)
    monkeypatch.setattr(ad.requests, "Session", lambda: session)
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")

    manifest = ad.run(settings)
    assert manifest["snapshots"] == 2 and manifest["rows"] == 3
    assert sorted(session.fetched) == sorted(files)
    stored = json.loads((ad.snapshot_dir(settings) / "manifest.json").read_text())
    assert stored["files"]["2026-12-15"]["sha"] == "sha-data/2026/12/15.csv"

    session.fetched.clear()
    ad.run(settings)
    assert session.fetched == []  # same SHAs: nothing downloaded again
