"""Build one metadata row per scheme: AMC, category, plan, option and the fund's own name.

Inputs   data/raw/amfi_daily/snapshots/*.parquet   (P3 ingest)
         data/raw/nav_archive/nav.parquet           (P2, for each scheme's NAV life)
         transform/seeds/category_map.csv           (hand-made map of AMFI's labels)
Output   data/interim/scheme_meta.parquet  + scheme_meta_profile.json

What the source can and can't tell us (found while building P3): AMFI regenerates old
daily reports from its *current* scheme master, so a 2006 file lists HDFC Top 100 as
'HDFC Large Cap Fund - IDCW Option' — a name and a term that didn't exist then. The
labels are therefore "last known" values, not point-in-time ones. We take each scheme's
most recent snapshot, and map AMFI's three generations of labels (pre-2018, SEBI 2017,
AMFI 2025) to one canonical category.

Plan and option come from AMFI's own Plan/Option columns where they exist (files from
Aug 2025) and from the scheme name otherwise. Where both exist, the name parser is
scored against AMFI's answer and the score goes into the profile.
"""

from __future__ import annotations

import csv
import json
import logging
import re
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from fundscope.config import Settings
from fundscope.ingest.amfi_daily import snapshot_dir
from fundscope.metadata.parse import normalise_option, normalise_plan, option_group, parse_name

log = logging.getLogger(__name__)

OUTPUT_FILE = "scheme_meta.parquet"
PROFILE_FILE = "scheme_meta_profile.json"

# For labels that don't say equity or debt (old 'Index Funds', 'Other ETFs', FoFs)
_DEBT_WORDS = re.compile(
    r"\b(gilt|g-?sec|sdl|bond|debt|psu|crisil|t-?bill|liquid|money market|treasury|"
    r"target maturity|corporate|income|overnight|bharat bond|bharat bond etf|1d rate)\b",
    re.IGNORECASE,
)
_GOLD_WORDS = re.compile(r"\b(gold|silver)\b", re.IGNORECASE)


def category_map_path(settings: Settings) -> Path:
    return settings.transform_dir / "seeds" / "category_map.csv"


def load_category_map(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return {row["section"]: row for row in csv.DictReader(fh)}


def infer_asset_class(name: str) -> str:
    if _GOLD_WORDS.search(name):
        return "Commodity"
    if _DEBT_WORDS.search(name):
        return "Debt"
    return "Equity"


def _latest_rows(settings: Settings):
    """Latest snapshot row per scheme, the latest row with AMFI's Plan column, NAV life."""
    import duckdb

    snaps = (snapshot_dir(settings) / "snapshots" / "*.parquet").as_posix()
    nav = (settings.raw_dir / "nav_archive" / "nav.parquet").as_posix()
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    con.execute(f"CREATE VIEW s AS SELECT * FROM read_parquet('{snaps}')")
    cur = con.execute("""
        SELECT scheme_code,
               -- newer files sometimes leave the name blank for schemes being wound down
               first_value(scheme_name IGNORE NULLS) OVER (
                   PARTITION BY scheme_code ORDER BY snapshot_date DESC, line_no
                   ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS scheme_name,
               amc, structure, section,
               isin_growth_payout, isin_reinvest,
               snapshot_date AS last_seen,
               min(snapshot_date) OVER w AS first_seen,
               count(DISTINCT section) OVER w AS n_labels
        FROM s
        WINDOW w AS (PARTITION BY scheme_code)
        QUALIFY row_number() OVER (PARTITION BY scheme_code
                                   ORDER BY snapshot_date DESC, line_no) = 1
    """)
    names = [d[0] for d in cur.description]
    latest = [dict(zip(names, row, strict=True)) for row in cur.fetchall()]
    explicit = con.execute("""
        SELECT scheme_code, plan AS amfi_plan, option AS amfi_option
        FROM s WHERE plan IS NOT NULL OR option IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY scheme_code
                                   ORDER BY snapshot_date DESC, line_no) = 1
    """).fetchall()
    # From Aug 2025 the name column holds the bare fund name; the last name written in the
    # old style (plan and option inside the name) is what the parser is scored on.
    old_names = dict(
        con.execute("""
        SELECT scheme_code, scheme_name FROM s
        WHERE plan IS NULL AND option IS NULL
          AND scheme_code IN (SELECT scheme_code FROM s WHERE plan IS NOT NULL)
        QUALIFY row_number() OVER (PARTITION BY scheme_code
                                   ORDER BY snapshot_date DESC, line_no) = 1
    """).fetchall()
    )
    life = {}
    if Path(nav).exists():
        life = {
            code: (first, last, n)
            for code, first, last, n in con.execute(f"""
                SELECT scheme_code, min(date)::DATE, max(date)::DATE, count(*)
                FROM read_parquet('{nav}') GROUP BY 1
            """).fetchall()
        }
    con.close()
    return latest, {c: (p, o) for c, p, o in explicit}, old_names, life


def build(settings: Settings) -> dict:
    cmap = load_category_map(category_map_path(settings))
    latest, explicit, old_names, life = _latest_rows(settings)

    rows, unmapped = [], {}
    agree = {"plan": [0, 0], "option": [0, 0]}  # [matches, compared]
    disagreements: list[dict] = []
    for r in latest:
        p = parse_name(r["scheme_name"] or "")
        amfi_plan, amfi_option = explicit.get(r["scheme_code"], (None, None))
        a_plan = normalise_plan(amfi_plan)
        a_opt, a_freq = normalise_option(amfi_option) if amfi_option else (None, None)
        if a_opt == "unknown":
            a_opt = None

        # score the name parser wherever AMFI gives the answer for an old-style name
        old = old_names.get(r["scheme_code"])
        if old:
            q = parse_name(old)
            if a_plan:
                agree["plan"][1] += 1
                agree["plan"][0] += q.plan == a_plan
            if a_opt:
                agree["option"][1] += 1
                same = option_group(q.option) == option_group(a_opt)
                agree["option"][0] += same
                if not same and len(disagreements) < 40:
                    disagreements.append({"old_name": old, "parsed": q.option,
                                          "amfi_option": amfi_option})  # fmt: skip

        m = cmap.get(r["section"])
        if m is None:
            unmapped[r["section"]] = unmapped.get(r["section"], 0) + 1
            m = {"era": None, "asset_class": "", "category": None, "vehicle": None}
        asset_class = m["asset_class"] or infer_asset_class(r["scheme_name"] or "")
        first_nav, last_nav, n_navs = life.get(r["scheme_code"], (None, None, 0))

        rows.append(
            {
                "scheme_code": r["scheme_code"],
                "scheme_name": r["scheme_name"],
                "fund_name": p.fund_name,
                "amc": r["amc"],
                "structure": r["structure"],
                "amfi_section": r["section"],
                "label_era": m["era"],
                "asset_class": asset_class,
                "category": m["category"],
                "vehicle": m["vehicle"],
                "plan": a_plan or p.plan,
                "plan_source": "amfi" if a_plan else "name",
                "option": a_opt or p.option,
                "option_group": option_group(a_opt or p.option),
                "idcw_frequency": a_freq if a_opt else p.idcw_frequency,
                "option_source": "amfi" if a_opt else "name",
                "legacy_class": p.legacy_class,
                "isin_growth_payout": r["isin_growth_payout"],
                "isin_reinvest": r["isin_reinvest"],
                "first_seen": r["first_seen"],
                "last_seen": r["last_seen"],
                "n_labels": r["n_labels"],
                "first_nav_date": first_nav,
                "last_nav_date": last_nav,
                "n_navs": n_navs,
            }
        )

    # how many share classes each fund has (same AMC, fund name and plan). An 'unknown'
    # option on a fund's only class usually means the fund simply has one option.
    classes: dict[tuple, int] = {}
    for r in rows:
        key = (r["amc"], r["fund_name"].lower(), r["plan"])
        classes[key] = classes.get(key, 0) + 1
    for r in rows:
        r["n_share_classes"] = classes[(r["amc"], r["fund_name"].lower(), r["plan"])]

    out = settings.interim_dir
    out.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist(rows)
    part = out / f"{OUTPUT_FILE}.part"
    pq.write_table(table, part, compression="zstd")
    part.replace(out / OUTPUT_FILE)

    prof = _profile(rows, life, agree, unmapped, disagreements)
    (out / PROFILE_FILE).write_text(json.dumps(prof, indent=2, default=str))
    _log_profile(prof)
    return prof


def _share(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def _profile(rows, life, agree, unmapped, disagreements) -> dict:
    def count(key):
        out: dict = {}
        for r in rows:
            out[str(r[key])] = out.get(str(r[key]), 0) + 1
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))

    codes = {r["scheme_code"] for r in rows}
    complete = [
        r for r in rows
        if r["amc"] and r["category"] and r["plan"] and r["option"] != "unknown"
    ]  # fmt: skip
    return {
        "schemes": len(rows),
        "nav_schemes": len(life),
        "nav_schemes_without_meta": len(set(life) - codes),
        "meta_schemes_without_nav": len(codes - set(life)),
        "complete_amc_category_plan_option": len(complete),
        "missing": {
            "amc": sum(not r["amc"] for r in rows),
            "category": sum(not r["category"] for r in rows),
            "option_unknown": sum(r["option"] == "unknown" for r in rows),
            "option_unknown_single_class": sum(
                r["option"] == "unknown" and r["n_share_classes"] == 1 for r in rows
            ),
        },
        "unmapped_sections": unmapped,
        "parser_vs_amfi": {
            "plan_accuracy": _share(*agree["plan"]),
            "plan_compared": agree["plan"][1],
            "option_accuracy": _share(*agree["option"]),
            "option_compared": agree["option"][1],
            "sample_disagreements": disagreements,
        },
        "by_label_era": count("label_era"),
        "by_asset_class": count("asset_class"),
        "by_vehicle": count("vehicle"),
        "by_plan": count("plan"),
        "by_option": count("option"),
        "by_category": count("category"),
        "by_structure": count("structure"),
        "amcs": len({r["amc"] for r in rows}),
    }


def _log_profile(p: dict) -> None:
    log.info("scheme metadata")
    log.info("  schemes        %s (%s with NAVs; %s NAV schemes missing)", f"{p['schemes']:,}",
             f"{p['nav_schemes']:,}", f"{p['nav_schemes_without_meta']:,}")  # fmt: skip
    log.info("  complete       %s have AMC + category + plan + option",
             f"{p['complete_amc_category_plan_option']:,}")  # fmt: skip
    log.info("  missing        %s", p["missing"])
    pa_ = p["parser_vs_amfi"]
    log.info("  name parser    plan %s of %s right, option %s of %s right vs AMFI's columns",
             pa_["plan_accuracy"], f"{pa_['plan_compared']:,}", pa_["option_accuracy"],
             f"{pa_['option_compared']:,}")  # fmt: skip
    if p["unmapped_sections"]:
        log.warning("  unmapped AMFI labels (add to category_map.csv): %s", p["unmapped_sections"])


__all__ = ["build", "infer_asset_class", "load_category_map"]
