"""scheme_meta built from tiny snapshots, plus sanity checks on the real category map."""

import csv
import json
import shutil
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from fundscope.config import PROJECT_ROOT, Settings
from fundscope.ingest.amfi_daily import SCHEMA, snapshot_dir
from fundscope.metadata import build as mb

REAL_MAP = PROJECT_ROOT / "transform" / "seeds" / "category_map.csv"


def _snap(day, rows):
    cols = {f.name: [] for f in SCHEMA}
    for i, r in enumerate(rows):
        full = {"snapshot_date": day, "line_no": i + 2, "structure": "Open", **r}
        for f in SCHEMA:
            cols[f.name].append(full.get(f.name))
    return pa.table(cols, schema=SCHEMA)


def _settings(tmp_path: Path) -> Settings:
    s = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    (s.transform_dir / "seeds").mkdir(parents=True)
    shutil.copy(REAL_MAP, s.transform_dir / "seeds" / "category_map.csv")
    out = snapshot_dir(s) / "snapshots"
    out.mkdir(parents=True)
    old = {"amc": "Axis Mutual Fund", "section": "Equity Scheme - Large Cap Fund"}
    pq.write_table(_snap(date(2025, 7, 31), [
        {**old, "scheme_code": 1, "scheme_name": "Axis Bluechip Fund - Direct Plan - Growth"},
        {**old, "scheme_code": 2, "scheme_name": "Axis Bluechip Fund - Regular Plan - IDCW"},
        {"amc": "ABN  AMRO Mutual Fund", "section": "Other Scheme - Index Funds",
         "scheme_code": 3, "scheme_name": "ABN Gilt Index Fund"},
    ]), out / "2025-07-31.parquet")  # fmt: skip
    new = {"amc": "Axis Mutual Fund", "section": "Equity Schemes - Large Cap Fund"}
    pq.write_table(_snap(date(2026, 12, 15), [
        {**new, "scheme_code": 1, "scheme_name": "Axis Large Cap Fund", "plan": "Direct Plan",
         "option": "Growth"},
        {**new, "scheme_code": 2, "scheme_name": None, "plan": "Regular Plan",
         "option": "IDCW Payout"},
    ]), out / "2026-12-15.parquet")  # fmt: skip
    nav = s.raw_dir / "nav_archive"
    nav.mkdir(parents=True)
    pq.write_table(
        pa.table({"scheme_code": [1, 1, 2, 3], "date": ["2013-01-02", "2026-12-15",
                                                        "2013-01-02", "2010-05-05"]}),
        nav / "nav.parquet",
    )  # fmt: skip
    return s


def test_build_scheme_meta(tmp_path):
    s = _settings(tmp_path)
    prof = mb.build(s)
    rows = {r["scheme_code"]: r for r in pq.read_table(s.interim_dir / mb.OUTPUT_FILE).to_pylist()}

    one = rows[1]
    assert one["fund_name"] == "Axis Large Cap Fund"  # latest name wins
    assert (one["category"], one["asset_class"]) == ("Large Cap", "Equity")
    assert one["vehicle"] == "active"
    assert (one["plan"], one["option"], one["plan_source"]) == ("direct", "growth", "amfi")
    assert one["n_labels"] == 2 and one["label_era"] == "amfi2025"
    assert one["first_nav_date"] == date(2013, 1, 2) and one["n_navs"] == 2

    two = rows[2]
    assert two["scheme_name"] == "Axis Bluechip Fund - Regular Plan - IDCW"  # blank name skipped
    assert (two["option"], two["option_group"]) == ("idcw_payout", "idcw")

    three = rows[3]
    assert (three["category"], three["vehicle"]) == ("Index Fund", "index")
    assert three["asset_class"] == "Debt"  # 'Gilt' in the name
    assert (three["plan_source"], three["option"]) == ("name", "unknown")

    assert prof["schemes"] == 3 and prof["nav_schemes_without_meta"] == 0
    assert prof["missing"]["category"] == 0 and prof["unmapped_sections"] == {}
    # the parser is scored on the old-style names of schemes 1 and 2
    assert prof["parser_vs_amfi"]["plan_compared"] == 2
    assert prof["parser_vs_amfi"]["plan_accuracy"] == 1.0
    assert prof["parser_vs_amfi"]["option_accuracy"] == 1.0
    assert json.loads((s.interim_dir / mb.PROFILE_FILE).read_text())["schemes"] == 3


def test_unmapped_label_is_reported(tmp_path):
    s = _settings(tmp_path)
    pq.write_table(_snap(date(2026, 12, 16), [
        {"amc": "New AMC", "section": "Brand New Category", "scheme_code": 9,
         "scheme_name": "New Fund - Growth"},
    ]), snapshot_dir(s) / "snapshots" / "2026-12-16.parquet")  # fmt: skip
    prof = mb.build(s)
    assert prof["unmapped_sections"] == {"Brand New Category": 1}
    assert prof["missing"]["category"] == 1


def test_real_category_map_is_well_formed():
    with REAL_MAP.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    sections = [r["section"] for r in rows]
    assert len(sections) == len(set(sections))
    assert {r["vehicle"] for r in rows} <= {"active", "index", "etf", "fof"}
    assert {r["era"] for r in rows} <= {"legacy", "sebi2017", "amfi2025"}
    assert all(r["category"] for r in rows)


def test_infer_asset_class():
    assert mb.infer_asset_class("Nippon India ETF Gold BeES") == "Commodity"
    assert mb.infer_asset_class("Bharat Bond ETF - April 2030") == "Debt"
    assert mb.infer_asset_class("UTI Nifty 50 Index Fund") == "Equity"
