"""Offline tests for the NAV archive ingest, using a tiny SQLite file with the real schema."""

import json
import sqlite3

import pyarrow.parquet as pq
import pytest
import zstandard

from fundscope.config import Settings
from fundscope.ingest import nav_archive as na

SCHEMA = """
CREATE TABLE schemes (scheme_code INTEGER PRIMARY_KEY, scheme_name TEXT);
CREATE TABLE securities (isin TEXT UNIQUE, type INTEGER, scheme_code INTEGER);
CREATE TABLE nav (scheme_code INTEGER, date, nav FLOAT);
"""


@pytest.fixture
def tiny_db(tmp_path):
    path = tmp_path / "funds.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO schemes VALUES (?, ?)",
        [(100, "Alpha Fund - Direct Plan - Growth"), (200, "Beta Fund"), (300, "Ghost")],
    )
    conn.executemany(
        "INSERT INTO securities VALUES (?, ?, ?)", [("INF000A01011", 0, 100), ("NOTAPP", 1, 200)]
    )
    conn.executemany(
        "INSERT INTO nav VALUES (?, ?, ?)",
        [
            (100, "2024-01-01", 10.0),
            (100, "2024-01-02", 10.5),
            (100, "2024-01-02", 10.5),  # duplicate pair
            (200, "2023-06-30", 25),  # integer stored in a FLOAT column
            (200, "2023-07-03", "#N/A"),  # text stored in a FLOAT column
            (200, "2023-07-04", None),
            (999, "2023-07-04", 1.0),  # scheme missing from schemes
        ],
    )
    conn.commit()
    conn.close()
    return path


def test_tag_from_url():
    url = "https://github.com/o/r/releases/download/v2026.12.17/funds.db.zst"
    assert na.tag_from_url(url) == "v2026.12.17"
    assert na.tag_from_url("https://example.com/funds.db.zst") is None


def test_decompress_roundtrip(tmp_path, tiny_db):
    original = tiny_db.read_bytes()
    zst = tmp_path / "funds.db.zst"
    zst.write_bytes(zstandard.ZstdCompressor().compress(original))
    out = tmp_path / "copy.db"
    assert na.decompress(zst, out) == len(original)
    assert out.read_bytes() == original
    assert not (tmp_path / "copy.db.part").exists()


def test_sqlite_to_parquet_keeps_every_row_and_splits_text_navs(tmp_path, tiny_db):
    out = tmp_path / "out"
    out.mkdir()
    counts = na.sqlite_to_parquet(tiny_db, out)
    assert counts == {"schemes": 3, "securities": 2, "nav": 7}

    nav = pq.read_table(out / "nav.parquet").to_pylist()
    text_row = next(r for r in nav if r["date"] == "2023-07-03")
    assert text_row["nav"] is None and text_row["nav_raw"] == "#N/A"
    int_row = next(r for r in nav if r["date"] == "2023-06-30")
    assert int_row["nav"] == 25.0 and int_row["nav_raw"] is None


def test_sqlite_to_parquet_batches(tmp_path, tiny_db, monkeypatch):
    monkeypatch.setattr(na, "BATCH_ROWS", 2)  # force several batches per table
    out = tmp_path / "out"
    out.mkdir()
    assert na.sqlite_to_parquet(tiny_db, out)["nav"] == 7


def test_profile_finds_the_planted_problems(tmp_path, tiny_db):
    out = tmp_path / "out"
    out.mkdir()
    na.sqlite_to_parquet(tiny_db, out)
    prof = na.profile(out)
    assert prof["nav"]["rows"] == 7
    assert prof["nav"]["first_date"] == "2023-06-30"
    assert prof["nav"]["last_date"] == "2024-01-02"
    assert prof["nav"]["text_nav"] == 1
    assert prof["nav"]["null_nav"] == 1
    assert prof["nav"]["duplicate_scheme_date_pairs"] == 1
    assert prof["nav"]["top_text_navs"] == {"#N/A": 1}
    assert prof["schemes"]["without_any_nav"] == 1
    assert prof["schemes"]["nav_codes_missing_from_schemes"] == 1
    assert prof["securities"]["isins_not_matching_IN_plus_10"] == 1


def test_run_end_to_end_then_skips_when_up_to_date(tmp_path, tiny_db, monkeypatch):
    zst_bytes = zstandard.ZstdCompressor().compress(tiny_db.read_bytes())
    downloads = []

    def fake_download(session, url, dest):
        downloads.append(url)
        dest.write_bytes(zst_bytes)
        return len(zst_bytes)

    monkeypatch.setattr(na, "resolve_latest", lambda session: na.Release("v1", "http://x/v1"))
    monkeypatch.setattr(na, "download", fake_download)
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")

    manifest = na.run(settings)
    out = na.archive_dir(settings)
    assert manifest["tag"] == "v1" and manifest["rows"]["nav"] == 7
    assert json.loads((out / "profile.json").read_text())["nav"]["rows"] == 7
    assert not (out / "funds.db").exists()  # decompressed db removed by default

    na.run(settings)  # same tag -> nothing to do
    assert len(downloads) == 1

    na.run(settings, force=True)
    assert len(downloads) == 2


def test_sqlite_connection_is_closed(tmp_path, tiny_db, monkeypatch):
    """Windows can't delete an open file, so the connection must be closed, not just committed."""
    opened = []
    real_connect = sqlite3.connect

    class Tracked(sqlite3.Connection):
        closed = False

        def close(self):
            Tracked.closed = True
            super().close()

    def connect(*args, **kwargs):
        conn = real_connect(*args, factory=Tracked, **kwargs)
        opened.append(conn)
        return conn

    monkeypatch.setattr(na.sqlite3, "connect", connect)
    out = tmp_path / "out"
    out.mkdir()
    na.sqlite_to_parquet(tiny_db, out)
    assert opened and Tracked.closed


def test_remove_file_retries_a_locked_file(tmp_path, monkeypatch):
    target = tmp_path / "funds.db"
    target.write_bytes(b"x")
    calls = {"n": 0}
    real_unlink = type(target).unlink

    def flaky_unlink(self, missing_ok=False):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("[WinError 32] in use")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(type(target), "unlink", flaky_unlink)
    assert na.remove_file(target, wait=0) is True
    assert calls["n"] == 3 and not target.exists()


def test_remove_file_gives_up_with_a_warning(tmp_path, monkeypatch, caplog):
    target = tmp_path / "funds.db"
    target.write_bytes(b"x")

    def locked(self, missing_ok=False):
        raise PermissionError("[WinError 32] in use")

    monkeypatch.setattr(type(target), "unlink", locked)
    assert na.remove_file(target, attempts=2, wait=0) is False
    assert "still locked" in caplog.text
