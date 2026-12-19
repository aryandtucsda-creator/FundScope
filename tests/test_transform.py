"""`fundscope build`: argument plumbing, input checks, and a real dbt build on tiny data.

The integration test writes a few hundred rows shaped exactly like the ingest outputs,
runs the real dbt project against them, and checks the warehouse. It needs dbt-duckdb
(the `dbt` extra) and takes about half a minute; without dbt it is skipped.

P6 adds a gold ETF with a 1:10 unit split and a one-day bad NAV, and a gold FoF with a
growth class and a monthly-payout class of unknown option, so every returns rule runs.
The returns models are then checked against the Python reference (fundscope.metrics).

P7 adds a second Large Cap direct plan (105) that falls and is merged away in mid-February,
so Finding 1 has a closed fund to keep in its denominator; the benchmark index fund (401)
grows slower than 101, and the regular twin (102) slower than its direct plan, so every
comparison has a clear winner. The findings marts are checked against
fundscope.metrics.findings.
"""

from __future__ import annotations

import math
from pathlib import Path

import duckdb
import pytest

from fundscope import cli
from fundscope import transform as tr
from fundscope.cli import main
from fundscope.config import PROJECT_ROOT, Settings
from fundscope.metrics import findings as fd
from fundscope.metrics import returns as rt
from fundscope.metrics import xirr as xr

START, END = "2025-01-01", "2025-03-31"
HOLIDAY = "2025-02-26"  # Mahashivratri: market shut, equity funds publish no NAV


def _days(where: str = "true") -> str:
    """SQL for the calendar days START..END that satisfy `where` (column d)."""
    return (
        f"select d::date as d from generate_series(date '{START}', date '{END}', "
        f"interval 1 day) t(d) where {where}"
    )


WEEKDAYS = f"isodow(d) <= 5 and d <> date '{HOLIDAY}'"


def write_fixtures(data: Path) -> None:
    for sub in ("raw/nav_archive", "raw/amfi_daily/snapshots", "raw/ter", "interim"):
        (data / sub).mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()

    def copy(sql: str, rel: str) -> None:
        con.sql(f"copy ({sql}) to '{(data / rel).as_posix()}' (format parquet)")

    nav = f"""
        select 101::bigint scheme_code, strftime(d, '%Y-%m-%d') date,
               10 + 0.01 * row_number() over (order by d) nav, null::varchar nav_raw
        from ({_days(WEEKDAYS)})
        union all  -- regular twin: one bad NAV, and a doubling on 3 Mar (a large move);
                   -- it grows a little slower than 101 (higher TER: P7 Finding 2)
        select 102, strftime(d, '%Y-%m-%d'),
               case when d = date '2025-01-15' then null
                    else (9.5 + 0.009 * row_number() over (order by d))
                         * (case when d >= date '2025-03-03' then 2 else 1 end) end,
               case when d = date '2025-01-15' then '#N/A' end
        from ({_days(WEEKDAYS)})
        union all  -- liquid fund: a NAV every calendar day, weekends included
        select 201, strftime(d, '%Y-%m-%d'), 1000 + row_number() over (order by d), null
        from ({_days()})
        union all  -- closed-ended plan that matured at the end of January
        select 301, strftime(d, '%Y-%m-%d'), 10.0, null
        from ({_days(WEEKDAYS + " and d <= date '2025-01-31'")})
        union all  -- Nifty 50 index fund: the Large Cap benchmark (P5); 101 beats it (P7)
        select 401, strftime(d, '%Y-%m-%d'), 100 + 0.08 * row_number() over (order by d), null
        from ({_days(WEEKDAYS)})
        union all  -- P7: a second Large Cap direct plan that falls and is merged away mid-Feb
        select 105, strftime(d, '%Y-%m-%d'), 20 - 0.02 * row_number() over (order by d), null
        from ({_days(WEEKDAYS + " and d <= date '2025-02-14'")})
        union all  -- gold ETF (P6): 1:10 unit split on 10 Feb, a bad NAV (x1.5) on 12 Mar
        select 501, strftime(d, '%Y-%m-%d'),
               (80 + 0.05 * row_number() over (order by d))
               * (case when d >= date '2025-02-10' then 0.1 else 1 end)
               * (case when d = date '2025-03-12' then 1.5 else 1 end), null
        from ({_days(WEEKDAYS)})
        union all  -- gold FoF, growth class (P6)
        select 503, strftime(d, '%Y-%m-%d'), 20 + 0.01 * row_number() over (order by d), null
        from ({_days(WEEKDAYS)})
        union all  -- the same FoF's payout class (option unknown): pays 2 % each month start
        select 504, strftime(d, '%Y-%m-%d'),
               (20 + 0.01 * row_number() over (order by d))
               * power(0.98, month(d) - 1), null
        from ({_days(WEEKDAYS)})
    """
    copy(nav, "raw/nav_archive/nav.parquet")

    copy(
        """
        select * from (values
            (101::bigint, 'Axis Large Cap Fund - Direct Plan - Growth'),
            (102, 'Axis Large Cap Fund - Regular Plan - Growth'),
            (105, 'Axis Bluechip Fund - Direct Plan - Growth'),
            (201, 'Axis Liquid Fund - Direct Plan - Growth'),
            (301, 'Axis FMP Series 1 - Growth'),
            (401, 'Axis Nifty 50 Index Fund - Direct Plan - Growth'),
            (501, 'Axis Gold ETF'),
            (503, 'Axis Gold Fund - Growth'),
            (504, 'Axis Gold Fund'),
            (999, 'Axis New Fund - Growth')
        ) t(scheme_code, scheme_name)""",
        "raw/nav_archive/schemes.parquet",
    )
    copy(
        """
        select * from (values
            ('INF846K01DP8', 0::bigint, 101::bigint),
            ('inf846k01dq6', 0, 102),
            ('INF846K01DR4', 0, 201)
        ) t(isin, type, scheme_code)""",
        "raw/nav_archive/securities.parquet",
    )

    snap = """
        select date '{day}' snapshot_date, scheme_code::bigint scheme_code, name scheme_name,
               null::varchar plan, null::varchar "option", isin isin_growth_payout,
               null::varchar isin_reinvest, nav, '{amfi_day}' nav_date,
               'Axis Mutual Fund' amc, structure, section, line_no::integer line_no
        from (values {rows}) t(scheme_code, name, isin, nav, structure, section, line_no)
    """
    copy(
        snap.format(
            day="2025-03-31",
            amfi_day="31-Mar-2025",
            rows="""
        (101, 'Axis Large Cap Fund - Direct Plan - Growth', 'INF846K01DP8', '11.23',
         'Open', 'Equity Scheme - Large Cap Fund', 3),
        (102, 'Axis Large Cap Fund - Regular Plan - Growth', 'NF846K01DQ6', '1,021.50',
         'Open', 'Equity Scheme - Large Cap Fund', 4),
        (201, 'Axis Liquid Fund - Direct Plan - Growth', 'INF846K01DR4', '1090',
         'Open', 'Debt Scheme - Liquid Fund', 7)""",
        ),
        "raw/amfi_daily/snapshots/2025-03-31.parquet",
    )
    copy(
        snap.format(
            day="2025-01-31",
            amfi_day="31-Jan-2025",
            rows="""
        (301, 'Axis FMP Series 1 - Growth', '-', 'N.A.', 'Close', 'Income', 3)""",
        ),
        "raw/amfi_daily/snapshots/2025-01-31.parquet",
    )

    copy(
        """
        select month, timestamptz '2025-02-28 18:00:00+00' as_of, 'abc123' "commit",
               'v1' layout, null::varchar nsdl_scheme_code, scheme_name,
               regular_base::double regular_base, regular_total::double regular_total,
               direct_base::double direct_base, direct_total::double direct_total
        from (values
            ('2025-02', 'AXIS LARGE CAP FUND', 1.5, 1.6, 0.6, 0.7),
            ('2025-02', 'Axis  Large Cap Fund', 1.5, 1.6, 0.6, 0.7),
            ('2025-02', 'Axis Liquid Fund', 0.2, 0.25, 0.1, 0.12),
            ('2025-01', 'Axis Liquid Fund - Retail', 0.2, 0.25, 0.1, 0.12)
        ) t(month, scheme_name, regular_base, regular_total, direct_base, direct_total)
    """,
        "raw/ter/ter_monthly.parquet",
    )

    copy(
        """
        select scheme_code::bigint scheme_code, scheme_name, fund_name,
               'Axis Mutual Fund' amc, structure, section amfi_section, era label_era,
               asset_class, category, vehicle, plan, 'name' plan_source,
               opt "option", opt option_group,
               null::varchar idcw_frequency,
               'name' option_source, null::varchar legacy_class,
               null::varchar isin_growth_payout, null::varchar isin_reinvest,
               first_nav::date first_seen, last_nav::date last_seen, 1::bigint n_labels,
               first_nav::date first_nav_date, last_nav::date last_nav_date,
               n_navs::bigint n_navs, 2::bigint n_share_classes
        from (select *, case when scheme_code in (501, 504) then 'unknown' else 'growth' end opt
        from (values
            (101, 'Axis Large Cap Fund - Direct Plan - Growth', 'Axis Large Cap Fund',
             'Open', 'Equity Scheme - Large Cap Fund', 'sebi2017', 'Equity', 'Large Cap',
             'active', 'direct', '2025-01-01', '2025-03-31', 63),
            (102, 'Axis Large Cap Fund - Regular Plan - Growth', 'Axis Large Cap Fund',
             'Open', 'Equity Scheme - Large Cap Fund', 'sebi2017', 'Equity', 'Large Cap',
             'active', 'regular', '2025-01-01', '2025-03-31', 63),
            (105, 'Axis Bluechip Fund - Direct Plan - Growth', 'Axis Bluechip Fund',
             'Open', 'Equity Scheme - Large Cap Fund', 'sebi2017', 'Equity', 'Large Cap',
             'active', 'direct', '2025-01-01', '2025-02-14', 33),
            (201, 'Axis Liquid Fund - Direct Plan - Growth', 'Axis Liquid Fund',
             'Open', 'Debt Scheme - Liquid Fund', 'sebi2017', 'Debt', 'Liquid',
             'active', 'direct', '2025-01-01', '2025-03-31', 90),
            (301, 'Axis FMP Series 1 - Growth', 'Axis FMP Series 1',
             'Close', 'Income', 'legacy', 'Debt', 'Debt - Legacy Income',
             'active', 'regular', '2025-01-01', '2025-01-31', 22),
            (401, 'Axis Nifty 50 Index Fund - Direct Plan - Growth', 'Axis Nifty 50 Index Fund',
             'Open', 'Other Scheme - Index Funds', 'sebi2017', 'Equity', 'Index Fund',
             'index', 'direct', '2025-01-01', '2025-03-31', 63),
            (501, 'Axis Gold ETF', 'Axis Gold ETF',
             'Open', 'Other Scheme - Gold ETF', 'sebi2017', 'Commodity', 'ETF - Gold',
             'etf', 'regular', '2025-01-01', '2025-03-31', 63),
            (503, 'Axis Gold Fund - Growth', 'Axis Gold Fund',
             'Open', 'Other Scheme - FoF Domestic', 'sebi2017', 'Commodity', 'FoF - Domestic',
             'fof', 'regular', '2025-01-01', '2025-03-31', 63),
            (504, 'Axis Gold Fund', 'Axis Gold Fund',
             'Open', 'Other Scheme - FoF Domestic', 'sebi2017', 'Commodity', 'FoF - Domestic',
             'fof', 'regular', '2025-01-01', '2025-03-31', 63),
            (999, 'Axis New Fund - Growth', 'Axis New Fund',
             'Open', 'Equity Scheme - Large Cap Fund', 'sebi2017', 'Equity', 'Large Cap',
             'active', 'regular', null, null, null)
        ) t(scheme_code, scheme_name, fund_name, structure, section, era, asset_class,
            category, vehicle, plan, first_nav, last_nav, n_navs))
    """,
        "interim/scheme_meta.parquet",
    )
    con.close()


def _settings(tmp_path: Path) -> Settings:
    return Settings(project_root=PROJECT_ROOT, data_dir=tmp_path / "data")


# ---------- plumbing (no dbt needed) ----------


def test_build_stops_early_when_inputs_are_missing(tmp_path):
    with pytest.raises(tr.BuildError, match="Run `fundscope ingest` first") as err:
        tr.run(_settings(tmp_path))
    assert "interim/scheme_meta.parquet" in str(err.value)


def test_dbt_args_and_env_use_forward_slashes(tmp_path):
    s = _settings(tmp_path)
    args = tr.dbt_args(
        s, select="dim_scheme+", target_path=tmp_path / "t", dbt_vars={"live_within_days": 7}
    )
    assert args[:1] == ["build"]
    assert args[args.index("--select") + 1] == "dim_scheme+"
    assert args[args.index("--project-dir") + 1] == str(PROJECT_ROOT / "transform")
    assert '"live_within_days": 7' in args[args.index("--vars") + 1]
    env = tr.dbt_env(s)
    assert "\\" not in env["FUNDSCOPE_DATA_DIR"] and "\\" not in env["FUNDSCOPE_WAREHOUSE"]
    assert env["FUNDSCOPE_WAREHOUSE"].endswith("warehouse/fundscope.duckdb")


def test_cli_build_passes_flags_and_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("FUNDSCOPE_DATA_DIR", str(tmp_path))
    seen = {}
    monkeypatch.setattr(cli, "run_build", lambda settings, **kw: seen.update(kw))
    assert main(["build", "--select", "fact_nav_daily", "--docs"]) == 0
    assert seen == {"select": "fact_nav_daily", "docs": True}

    def fail(settings, **kw):
        raise tr.BuildError("boom")

    monkeypatch.setattr(cli, "run_build", fail)
    assert main(["build"]) == 1


def test_env_is_restored_after_build(monkeypatch):
    monkeypatch.setenv("FUNDSCOPE_WAREHOUSE", "before")
    with tr._env({"FUNDSCOPE_WAREHOUSE": "during", "FUNDSCOPE_X": "1"}):
        import os

        assert os.environ["FUNDSCOPE_WAREHOUSE"] == "during"
    import os

    assert os.environ["FUNDSCOPE_WAREHOUSE"] == "before"
    assert "FUNDSCOPE_X" not in os.environ


# ---------- the real dbt project on tiny data ----------


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    pytest.importorskip("dbt.cli.main", reason="dbt-duckdb not installed (the dbt extra)")
    tmp = tmp_path_factory.mktemp("wh")
    s = _settings(tmp)
    write_fixtures(s.data_dir)
    # 1 large move in ~300 rows is far above the real-data limit of 0.1 %. Three months
    # of data: 1- and 2-month windows, a 30-day sibling overlap, and a "market" of the two
    # Large Cap classes.
    dbt_vars = {
        "large_move_max_share": 0.05,
        "rolling_window_months": [1, 2],
        "sip_window_months": [1, 2],
        "return_sibling_min_days": 30,
        "return_market_min_funds": 2,
        # P7: tiny peer groups, 1-2 month SIPs, and the one TER month (Feb 2025)
        "findings_min_funds": 1,
        "regular_cost_window_months": [1, 2],
        "regular_cost_min_full_months": 1,
        "regular_cost_min_check_days": 30,
        "direct_plans_start": "2025-01-01",
        "ter_check_from": "2025-01-01",
        "ter_check_to": "2025-02-01",
        "ter_window_months": [1],
        "ter_min_peers": 1,
    }
    tr.run(s, target_path=tmp / "dbt_target", dbt_vars=dbt_vars)
    con = duckdb.connect(str(s.warehouse_path), read_only=True)
    yield s, con, tmp, dbt_vars
    con.close()


def q(con, sql):
    return con.sql(sql).fetchall()


def test_dims_one_row_per_scheme_with_status(built):
    _, con, *_ = built
    assert q(con, "select scheme_code, status from core.dim_scheme order by 1") == [
        (101, "live"),
        (102, "live"),
        (105, "closed"),
        (201, "live"),
        (301, "closed"),
        (401, "live"),
        (501, "live"),
        (503, "live"),
        (504, "live"),
        (999, "no_nav"),
    ]
    assert q(con, "select amc_name, n_schemes, n_live_schemes from core.dim_amc") == [
        ("Axis Mutual Fund", 10, 7),
    ]
    # every canonical category in the seed, with its scheme count
    assert q(con, "select n_schemes from core.dim_category where category = 'Large Cap'") == [
        (4,),
    ]


def test_fact_nav_drops_only_the_bad_row_and_flags_the_jump(built):
    _, con, *_ = built
    n_raw = q(con, "select count(*) from staging.stg_nav")[0][0]
    n_fact = q(con, "select count(*) from core.fact_nav_daily")[0][0]
    assert n_fact == n_raw - 1
    assert q(con, "select nav_raw from staging.stg_nav where not is_valid") == [("#N/A",)]
    assert q(
        con,
        "select scheme_code, nav_date::varchar from core.fact_nav_daily where is_large_move "
        "order by 1, 2",
    ) == [
        (102, "2025-03-03"),  # the doubling
        (501, "2025-02-10"),  # the ETF's 1:10 split
        (501, "2025-03-12"),  # the bad NAV ...
        (501, "2025-03-13"),  # ... and the return to normal
    ]
    assert q(con, "select count(*) from audit.qa_nav_large_moves") == [(4,)]
    # the gap left by the bad row shows up as a 2-day gap, not a missing link
    assert q(
        con,
        "select gap_days from core.fact_nav_daily "
        "where scheme_code = 102 and nav_date = '2025-01-16'",
    ) == [(2,)]


def test_dim_date_reads_trading_days_from_equity_navs(built):
    _, con, *_ = built
    rows = dict(q(con, "select date_day::varchar, is_trading_day from core.dim_date"))
    assert rows["2025-01-06"] is True  # Monday
    assert rows["2025-01-04"] is False  # Saturday: only the liquid fund has a NAV
    assert rows[HOLIDAY] is False  # weekday holiday
    assert q(
        con,
        "select financial_year, fy_quarter from core.dim_date "
        "where date_day in ('2025-03-31', '2025-04-01') order by date_day",
    ) == [
        ("FY2024-25", 4),
    ]
    assert q(
        con,
        "select date_day::varchar from core.dim_date "
        "where is_last_trading_day_of_month and month = 2",
    ) == [("2025-02-28",)]


def test_staging_repairs_isins_and_nav_text(built):
    _, con, *_ = built
    got = dict(q(con, "select scheme_code, isin_growth_payout from staging.stg_amfi_daily"))
    assert got[102] == "INF846K01DQ6"  # lost leading I restored
    assert got[301] is None  # "-" is not an ISIN
    navs = dict(q(con, "select scheme_code, nav from staging.stg_amfi_daily"))
    assert navs[102] == 1021.5 and navs[301] is None
    assert q(con, "select isin from staging.stg_securities where scheme_code = 102") == [
        ("INF846K01DQ6",),  # lowercase fixed
    ]


def test_ter_deduplicated_per_fund_and_month(built):
    _, con, *_ = built
    assert q(
        con,
        "select fund_key, n_source_rows, regular_minus_direct_ter "
        "from core.fact_ter_monthly order by 1",
    ) == [
        ("axis large cap fund", 2, pytest.approx(0.9)),
        ("axis liquid fund", 1, pytest.approx(0.13)),
        ("axis liquid fund - retail", 1, pytest.approx(0.13)),
    ]


def test_row_counts_cover_every_layer(built):
    s, *_ = built
    counts = {model: n for _, model, n, _ in tr.row_counts(s.warehouse_path)}
    assert counts["nav_archive.nav"] == counts["stg_nav"] == counts["fact_nav_daily"] + 1
    assert counts["dim_scheme"] == counts["interim.scheme_meta"] == 10
    assert counts["int_twin_pairs"] == 1 and counts["int_benchmark_map"] == 3
    assert counts["mart_regular_cost"] == 3 and counts["mart_headlines"] >= 1


def test_twins_pair_direct_with_regular_on_nav_evidence(built):
    _, con, *_ = built
    # 102 has a bad NAV and a doubling, yet tracks 101 on all but ~2 days
    assert q(
        con,
        "select direct_code, regular_code, match_method, nav_confirmed, confidence "
        "from intermediate.int_twin_pairs",
    ) == [(101, 102, "exact_name", True, "high")]
    # the liquid fund (201) and the index fund (401) have no regular plan: no twin
    assert q(con, "select count(*) from intermediate.int_twin_candidates") == [(1,)]


def test_ter_follows_renames_and_reaches_scheme_codes(built):
    _, con, *_ = built
    assert q(
        con,
        "select ter_fund_key, fund_key, match_method from intermediate.int_ter_fund_links "
        "order by 1",
    ) == [
        ("axis large cap fund", "axis large cap fund", "exact"),
        ("axis liquid fund", "axis liquid fund", "exact"),
        ("axis liquid fund - retail", "axis liquid fund", "renamed"),
    ]
    rows = q(
        con,
        "select month_start::varchar, scheme_code, ter_total from intermediate.int_ter_matched "
        "order by 1, 2",
    )
    assert rows == [
        ("2025-01-01", 201, pytest.approx(0.12)),  # January row filed under the old name
        ("2025-02-01", 101, pytest.approx(0.7)),  # direct plan -> Direct column
        ("2025-02-01", 102, pytest.approx(1.6)),  # regular plan -> Regular column
        ("2025-02-01", 201, pytest.approx(0.12)),
    ]


def test_benchmark_map_uses_the_category_index_fund(built):
    _, con, *_ = built
    assert q(
        con,
        "select scheme_code, index_name, benchmark_direct_code, basis "
        "from intermediate.int_benchmark_map order by 1",
    ) == [
        (101, "Nifty 50", 401, "category"),
        (102, "Nifty 50", 401, "category"),
        (105, "Nifty 50", 401, "category"),
    ]


def test_closure_types_and_match_rates(built):
    _, con, *_ = built
    sql = "select scheme_code, closure_type from intermediate.int_scheme_enriched"
    assert dict(q(con, sql)) == {
        101: "live",
        102: "live",
        105: "merged_or_wound_up",
        201: "live",
        301: "matured",
        401: "live",
        501: "live",
        503: "live",
        504: "live",
        999: "no_nav",
    }
    rates = {m: (a, b) for _, m, a, b in q(con, "select * from audit.audit_match_rates")}
    assert {m: (a, b) for _, m, a, b in tr.match_rates(built[0].warehouse_path)} == rates
    assert rates["direct plans, live (non-ETF)"] == (1, 3)
    assert rates["active equity share classes with a benchmark"] == (3, 3)
    assert rates["growth-like share classes whose returns are a total return"] == (8, 9)


# ---------- P6: returns ----------


def _adj_navs(con, code: int):
    import pandas as pd

    rows = q(
        con,
        f"select nav_date, adj_nav from returns.fact_return_daily "
        f"where in_series and scheme_code = {code} order by 1",
    )
    return pd.Series([r[1] for r in rows], index=pd.to_datetime([r[0] for r in rows]))


def test_returns_screen_split_spike_and_outlier(built):
    _, con, *_ = built
    assert q(
        con,
        "select scheme_code, nav_date::varchar, anomaly, in_series "
        "from returns.fact_return_daily where anomaly is not null order by 1, 2",
    ) == [
        (102, "2025-03-03", "equity_outlier", True),  # doubled while the market did not
        (501, "2025-02-10", "rebase", True),
        (501, "2025-03-12", "bad_nav", False),  # dropped from the series
    ]
    # the split's power of ten is taken out, the rest of the day's move kept: the index
    # carries on as if no split happened, so it ends at 10x the post-split NAV
    nav, adj = q(
        con,
        "select nav, adj_nav from returns.fact_return_daily "
        "where scheme_code = 501 and nav_date = '2025-03-31'",
    )[0]
    assert adj == pytest.approx(10 * nav, rel=1e-12)
    # the step after the dropped spike spans it: 11 Mar -> 13 Mar
    assert q(
        con,
        "select prev_nav_date::varchar from returns.fact_return_daily "
        "where scheme_code = 501 and nav_date = '2025-03-13'",
    ) == [("2025-03-11",)]
    # the zeroed doubling: 102's index ends near half its published NAV
    nav, adj = q(
        con,
        "select nav, adj_nav from returns.fact_return_daily "
        "where scheme_code = 102 and nav_date = '2025-03-31'",
    )[0]
    assert adj == pytest.approx(nav / 2, rel=0.002)
    # untouched classes: the index is the NAV
    assert q(
        con,
        "select max(abs(adj_nav / nav - 1)) from returns.fact_return_daily "
        "where scheme_code in (101, 105, 201, 401, 503, 504)",
    )[0][0] == pytest.approx(0, abs=1e-12)
    assert q(con, "select count(*) from audit.qa_return_anomalies") == [(3,)]


def test_return_basis_spots_the_payout_class(built):
    _, con, *_ = built
    got = {
        r[0]: r[1:]
        for r in q(
            con,
            "select scheme_code, return_basis, is_total_return, sibling_code, sibling_drift "
            "from returns.dim_return_basis",
        )
    }
    assert got[503][:2] == ("growth", True)
    assert got[501][:3] == ("assumed_growth", True, None)  # an ETF: nothing to compare
    basis, total, sibling, drift = got[504]
    assert (basis, total, sibling) == ("payout_suspected", False, 503)
    # two 2 % payouts in the 89 days from 1 Jan to 31 Mar
    assert drift == pytest.approx(2 * math.log(0.98) * 365 / 89, rel=1e-9)
    assert 999 not in got  # no NAVs


def test_month_end_and_sip_prices(built):
    _, con, *_ = built
    rows = q(
        con,
        "select month_start::varchar, sip_nav_date::varchar, has_sip_price, "
        "price_date::varchar, has_month_end_price "
        "from returns.fact_nav_monthly where scheme_code = 101 order by 1",
    )
    assert rows == [
        ("2025-01-01", "2025-01-01", True, "2025-01-31", True),
        ("2025-02-01", "2025-02-03", True, "2025-02-28", True),  # 1 Feb was a Saturday
        ("2025-03-01", "2025-03-03", True, "2025-03-31", True),
    ]
    # the FMP matured on 31 Jan: one month only
    assert q(con, "select count(*) from returns.fact_nav_monthly where scheme_code = 301") == [(1,)]


def test_rolling_returns_match_the_python_reference(built):
    _, con, *_ = built
    codes = [r[0] for r in q(con, "select scheme_code from returns.dim_return_basis")]
    compared = 0
    for code in codes:
        prices = _adj_navs(con, code)
        for months in (1, 2):
            want = rt.rolling_cagr(prices, months)
            got = dict(
                q(
                    con,
                    "select start_month, cagr from returns.mart_rolling_returns "
                    f"where scheme_code = {code} and window_months = {months}",
                )
            )
            assert {d.date() for d in want.index} == set(got), (code, months)
            for start, row in want.iterrows():
                assert got[start.date()] == pytest.approx(row["cagr"], rel=1e-9)
                compared += 1
    assert compared >= 20


def test_sip_returns_match_the_python_reference(built):
    import pandas as pd

    _, con, *_ = built
    rows = q(
        con,
        "select scheme_code, window_months, end_month, instalments, invested, units, value, "
        "xirr from returns.mart_sip_returns order by 1, 2",
    )
    assert {(r[0], r[1]) for r in rows} >= {(101, 1), (101, 2), (504, 2)}
    for code, months, end_month, n, invested, units, value, rate in rows:
        first = pd.Timestamp(end_month) - pd.DateOffset(months=months - 1)
        want = xr.sip_outcome(
            _adj_navs(con, code),
            first,
            months,
            10_000.0,
            value_date=pd.Timestamp(end_month) + pd.offsets.MonthEnd(0),
        )
        assert n == months and invested == pytest.approx(10_000 * months)
        assert units == pytest.approx(want.units, rel=1e-12)
        assert value == pytest.approx(want.value, rel=1e-12)
        assert rate == pytest.approx(want.xirr, abs=1e-9)


# ---------- P7: findings ----------


def test_active_vs_passive_keeps_the_closed_fund_in_the_denominator(built):
    _, con, *_ = built
    rows = q(
        con,
        "select scheme_code, window_months, start_month::varchar, status, beat, behind_at_exit "
        "from findings.fact_active_vs_passive order by 2, 3, 1",
    )
    # direct plans only: the regular plan (102) has no regular index class to compare with
    assert rows == [
        (101, 1, "2025-01-01", "survived", True, None),
        (105, 1, "2025-01-01", "closed", False, True),  # fell, then merged away on 14 Feb
        (101, 1, "2025-02-01", "survived", True, None),  # 105 had no fresh February price
        (101, 2, "2025-01-01", "survived", True, None),
        (105, 2, "2025-01-01", "closed", False, True),
    ]
    # the same scorecards from the Python reference
    bench = {m: rt.rolling_cagr(_adj_navs(con, 401), m)["cagr"] for m in (1, 2)}
    shares = {}
    for months in (1, 2):
        for start in bench[months].index:
            cagrs = []
            for code in (101, 105):
                alive = rt.month_end_prices(_adj_navs(con, code))
                if start in alive.index and alive.loc[start, "fresh"]:
                    roll = rt.rolling_cagr(_adj_navs(con, code), months)["cagr"]
                    cagrs.append(roll.get(start))
            card = fd.share_beating(cagrs, bench[months][start])
            shares.setdefault(months, []).append(card)
    got = {
        (r[0], r[1]): r[2:]
        for r in q(
            con,
            "select peer_group, window_months, n_windows, share_beating, "
            "share_beating_survivors_only, survival_rate, latest_share_beating "
            "from findings.mart_active_vs_passive where plan = 'direct'",
        )
    }
    for months, cards in shares.items():
        want = (
            len(cards),
            pytest.approx(sum(c.share_beating for c in cards) / len(cards)),
            pytest.approx(sum(c.share_beating_survivors_only for c in cards) / len(cards)),
            pytest.approx(sum(c.survival_rate for c in cards) / len(cards)),
            pytest.approx(cards[-1].share_beating),
        )
        assert got[("Large Cap", months)] == want
        assert got[("All covered equity", months)] == want
    assert got[("Large Cap", 1)][1] == pytest.approx((1 / 2 + 1 / 1) / 2)
    # the closed fund's return to its last NAV, beside the benchmark's over the same days
    fund_ret, bench_ret, exit_date = q(
        con,
        "select fund_return_to_exit, benchmark_return_to_exit, exit_date::varchar "
        "from findings.fact_active_vs_passive where scheme_code = 105 and window_months = 1",
    )[0]
    f, b = _adj_navs(con, 105), _adj_navs(con, 401)
    assert exit_date == "2025-02-14"
    assert fund_ret == pytest.approx(f["2025-02-14"] / f["2025-01-31"] - 1)
    assert bench_ret == pytest.approx(b["2025-02-14"] / b["2025-01-31"] - 1)


def test_regular_cost_matches_the_python_reference(built):
    import pandas as pd

    _, con, *_ = built
    pair = q(
        con,
        "select direct_code, regular_code, is_included, life_drift, ter_gap_v1, nav_gap_v1 "
        "from findings.dim_regular_cost_pair",
    )
    assert len(pair) == 1
    direct, regular, included, drift, ter_gap, nav_gap = pair[0]
    assert (direct, regular, included) == (101, 102, True)
    assert drift > 0  # the direct plan grew faster over the shared life
    assert ter_gap == pytest.approx(1.6 - 0.7)  # February's Regular and Direct TERs
    d, r = rt.month_end_prices(_adj_navs(con, 101)), rt.month_end_prices(_adj_navs(con, 102))
    jan, feb = pd.Timestamp("2025-01-01"), pd.Timestamp("2025-02-01")
    days = (d.loc[feb, "price_date"] - d.loc[jan, "price_date"]).days
    log_gap = math.log(d.loc[feb, "price"] / d.loc[jan, "price"]) - math.log(
        r.loc[feb, "price"] / r.loc[jan, "price"]
    )
    assert nav_gap == pytest.approx(100 * log_gap * 365 / days)

    rows = q(
        con,
        "select window_months, is_full, end_month, instalments, invested, value_direct, "
        "value_regular, gap_rupees, xirr_direct, xirr_regular "
        "from findings.mart_regular_cost order by is_full, window_months",
    )
    assert [(r[0], r[1]) for r in rows] == [(1, False), (2, False), (3, True)]
    for months, _full, end_month, n, invested, vd, vr, gap, xd, xreg in rows:
        first = pd.Timestamp(end_month) - pd.DateOffset(months=months - 1)
        want = fd.twin_sip_gap(
            _adj_navs(con, 101),
            _adj_navs(con, 102),
            first,
            months,
            value_date=pd.Timestamp(end_month) + pd.offsets.MonthEnd(0),
        )
        assert n == months and invested == pytest.approx(10_000 * months)
        assert vd == pytest.approx(want.direct.value, rel=1e-12)
        assert vr == pytest.approx(want.regular.value, rel=1e-12)
        assert gap == pytest.approx(want.gap_rupees, rel=1e-9) and gap > 0
        assert xd == pytest.approx(want.direct.xirr, abs=1e-9)
        assert xreg == pytest.approx(want.regular.xirr, abs=1e-9)
    # the summary: one Large Cap pair, the full run labelled since_2013 (fixture start)
    windows = dict(
        q(
            con,
            "select sip_window, n_pairs from findings.mart_regular_cost_by_category "
            "where effective_category = 'Large Cap'",
        )
    )
    assert windows == {"1": 1, "2": 1, "since_2013": 1}


def test_ter_vs_returns_ranks_within_peer_groups(built):
    _, con, *_ = built
    rows = q(
        con,
        "select scheme_code, plan, start_month::varchar, ter_total, ter_quintile, rel_cagr, cagr "
        "from findings.fact_ter_vs_returns order by 1",
    )
    assert [r[:5] for r in rows] == [
        (101, "direct", "2025-02-01", pytest.approx(0.7), 1),
        (102, "regular", "2025-02-01", pytest.approx(1.6), 1),
    ]
    for code, *_rest, rel, cagr in rows:
        assert rel == 0  # alone in its peer group
        want = rt.rolling_cagr(_adj_navs(con, code), 1).loc["2025-02-01", "cagr"]
        assert cagr == pytest.approx(want, rel=1e-9)


def test_headlines_are_printed_from_the_mart(built):
    s, *_ = built
    keys = {row[1] for row in tr.headlines(s.warehouse_path)}
    # fixture data: three months, so only the full-run SIP and the TER check have inputs
    assert keys == {"f2_equity_since_2013_gap_rupees", "f2_ter_check"}


def test_headline_values_read_like_prose():
    assert tr.format_value(0.415, "share") == "41.5 %"
    assert tr.format_value(163_695, "rupees") == "Rs 1.64 lakh"
    assert tr.format_value(9_500, "rupees") == "Rs 9,500"
    assert tr.format_value(0.0115, "rate") == "+1.15 % a year"
    assert tr.format_value(0.004, "points") == "0.004 points"


# ---------- runs last: it closes the shared connection ----------


def test_unmapped_amfi_label_fails_the_build(built):
    s, con, tmp, dbt_vars = built
    con.close()  # release the file so dbt can write to it
    bad = s.data_dir / "raw/amfi_daily/snapshots/2025-02-28.parquet"
    duckdb.sql(
        "copy (select * replace ('Equity Scheme - Space Fund' as section, "
        "date '2025-02-28' as snapshot_date) "
        f"from '{(s.data_dir / 'raw/amfi_daily/snapshots/2025-03-31.parquet').as_posix()}' "
        f"limit 1) to '{bad.as_posix()}' (format parquet)"
    )
    try:
        with pytest.raises(tr.BuildError, match="FAIL or ERROR"):
            tr.run(s, select="stg_amfi_daily", target_path=tmp / "dbt_target", dbt_vars=dbt_vars)
    finally:
        bad.unlink()
