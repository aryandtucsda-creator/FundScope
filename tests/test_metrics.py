"""The returns engine against numbers worked out by hand (P6).

Each expected value is written as the arithmetic that produces it, so a reader can
redo it on paper or in Excel.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from fundscope.metrics import returns as rt
from fundscope.metrics import xirr as xr


def navs(pairs: dict[str, float]) -> pd.Series:
    return pd.Series(pairs, dtype=float)


# ---------- daily returns ----------


def test_daily_simple_and_log_returns():
    s = navs({"2025-01-01": 10.0, "2025-01-02": 11.0, "2025-01-03": 9.9})
    assert rt.simple_returns(s).tolist()[1:] == pytest.approx([0.10, -0.10])
    # log returns add up: ln(9.9 / 10)
    assert rt.log_returns(s).sum() == pytest.approx(math.log(0.99))


def test_returns_sort_by_date_and_skip_missing():
    s = navs({"2025-01-03": 9.9, "2025-01-01": 10.0, "2025-01-02": np.nan})
    assert rt.simple_returns(s).tolist()[1:] == pytest.approx([-0.01])


# ---------- CAGR ----------


def test_cagr_doubling_in_three_years():
    # 100 -> 200 in 3 x 365 days: 2 ** (1/3) - 1
    assert rt.cagr(100, 200, 3 * 365) == pytest.approx(2 ** (1 / 3) - 1)  # 25.99 %


def test_cagr_ten_percent_a_year():
    # 100 -> 121 in two years is exactly 10 % a year (1.1 x 1.1 = 1.21)
    assert rt.cagr(100, 121, 730) == pytest.approx(0.10)


def test_cagr_uses_actual_days():
    # one leap year (366 days) of 10 %: slightly less than 10 % a 365-day year
    assert rt.cagr(100, 110, 366) == pytest.approx(1.1 ** (365 / 366) - 1)


def test_annualise_edge_cases():
    assert rt.annualise(0.10, 365) == pytest.approx(0.10)
    assert rt.annualise(-1.0, 365) == -1.0  # lost everything
    with pytest.raises(ValueError):
        rt.annualise(0.1, 0)
    with pytest.raises(ValueError):
        rt.cagr(0, 10, 365)


# ---------- month-end grid and rolling windows ----------


def test_month_end_price_is_last_nav_and_must_be_fresh():
    s = navs(
        {
            "2025-01-29": 10.0,  # Wednesday; markets "closed" 30-31 Jan in this example
            "2025-02-03": 10.5,
            "2025-02-10": 10.8,  # fund stops publishing after 10 Feb
            "2025-03-31": 11.0,
        }
    )
    got = rt.month_end_prices(s)
    assert got.loc["2025-01-01", "price"] == 10.0 and got.loc["2025-01-01", "fresh"]
    # 10 Feb is 18 days before 28 Feb: too old to stand for February
    assert got.loc["2025-02-01", "price"] == 10.8 and not got.loc["2025-02-01", "fresh"]
    assert got.loc["2025-03-01", "fresh"]


def test_rolling_cagr_on_month_ends():
    # NAV grows exactly 1 % a month, priced on each month end of 2024 and January 2025
    ends = pd.date_range("2024-01-31", "2025-01-31", freq="ME")
    s = pd.Series([100 * 1.01**i for i in range(len(ends))], index=ends)
    got = rt.rolling_cagr(s, 12)
    assert len(got) == 1  # only Jan 2024 -> Jan 2025 fits in 13 month ends
    row = got.iloc[0]
    assert row["total_return"] == pytest.approx(1.01**12 - 1)  # 12.68 %
    # 31 Jan 2024 -> 31 Jan 2025 is 366 days (2024 is a leap year)
    assert row["cagr"] == pytest.approx((1.01**12) ** (365 / 366) - 1)
    # three-month windows: one per start month that has an end three months later
    three = rt.rolling_cagr(s, 3)
    assert len(three) == 10
    assert three["total_return"].tolist() == pytest.approx([1.01**3 - 1] * 10)


def test_rolling_cagr_skips_windows_with_a_stale_end():
    ends = pd.date_range("2024-01-31", "2024-04-30", freq="ME")
    s = pd.Series([100.0, 101.0, 102.0, 103.0], index=ends)
    s = s.drop(pd.Timestamp("2024-03-31"))
    s[pd.Timestamp("2024-03-15")] = 101.5  # March's last NAV is 16 days old
    got = rt.rolling_cagr(s, 1)
    assert [d.strftime("%Y-%m") for d in got.index] == ["2024-01"]  # Feb->Mar, Mar->Apr gone


# ---------- XIRR ----------


def test_xirr_one_year_ten_percent():
    # pay 1,000, get 1,100 back 365 days later: 10 %
    assert xr.xirr([-1000, 1100], ["2021-01-01", "2022-01-01"]) == pytest.approx(0.10)


def test_xirr_matches_excel_documentation_example():
    # Microsoft's XIRR help page: these flows give 0.373362535 (37.34 %)
    amounts = [-10000, 2750, 4250, 3250, 2750]
    dates = ["2008-01-01", "2008-03-01", "2008-10-30", "2009-02-15", "2009-04-01"]
    assert xr.xirr(amounts, dates) == pytest.approx(0.373362535, abs=1e-8)
    assert xr.xnpv(0.373362535, amounts, dates) == pytest.approx(0, abs=1e-3)


def test_xirr_negative_and_no_sign_change():
    # lose 20 % in 365 days
    assert xr.xirr([-1000, 800], ["2021-01-01", "2022-01-01"]) == pytest.approx(-0.20)
    with pytest.raises(ValueError, match="payment and a receipt"):
        xr.xirr([1000, 800], ["2021-01-01", "2022-01-01"])


def test_xirr_falls_back_to_bisection_from_a_bad_guess():
    amounts, dates = [-1000, 3000], ["2021-01-01", "2022-01-01"]  # 200 %
    assert xr.xirr(amounts, dates, guess=500.0) == pytest.approx(2.0)


def test_xirr_many_agrees_with_one_at_a_time():
    flows = {
        "a": ([-1000, 1100], ["2021-01-01", "2022-01-01"]),
        "b": (
            [-10000, 2750, 4250, 3250, 2750],
            ["2008-01-01", "2008-03-01", "2008-10-30", "2009-02-15", "2009-04-01"],
        ),
        "c": ([-1000, -1000, 1500], ["2020-01-01", "2020-07-01", "2021-01-01"]),
        "d": ([500, 600], ["2020-01-01", "2021-01-01"]),  # no payment: no rate
    }
    keys, years, amounts = [], [], []
    for k, (a, d) in flows.items():
        t = (pd.to_datetime(d) - pd.Timestamp(d[0])).days / 365
        keys += [k] * len(a)
        years += list(t)
        amounts += a
    got = xr.xirr_many(np.array(keys), np.array(years), np.array(amounts, dtype=float))
    for k in "abc":
        assert got[k] == pytest.approx(xr.xirr(*flows[k]), abs=1e-8)
    assert math.isnan(got["d"])


# ---------- SIP ----------


def _three_month_navs() -> pd.Series:
    # NAV 10 on 1 Jan, 12.50 on 1 Feb, 8 on 1 Mar (a Saturday holiday: bought 3 Mar), 10 at
    # the end of March
    return navs(
        {
            "2025-01-01": 10.0,
            "2025-02-03": 12.5,  # 1-2 Feb is a weekend: the SIP buys on Monday 3 Feb
            "2025-03-03": 8.0,
            "2025-03-31": 10.0,
        }
    )


def test_sip_buys_on_first_nav_of_each_month():
    buys = xr.sip_purchases(_three_month_navs(), "2025-01", 3, amount=1000)
    assert [d.strftime("%Y-%m-%d") for d in buys["date"]] == [
        "2025-01-01",
        "2025-02-03",
        "2025-03-03",
    ]
    # 1000/10 + 1000/12.5 + 1000/8 = 100 + 80 + 125 units
    assert buys["units"].tolist() == pytest.approx([100, 80, 125])


def test_sip_outcome_rupee_cost_averaging():
    res = xr.sip_outcome(_three_month_navs(), "2025-01", 3, amount=1000)
    assert res.invested == 3000
    assert res.units == pytest.approx(305)
    assert res.value == pytest.approx(3050)  # 305 units x NAV 10 on 31 Mar
    assert res.gain == pytest.approx(50)
    # the rate really does zero the cash flows
    flows = [-1000, -1000, -1000, 3050]
    dates = ["2025-01-01", "2025-02-03", "2025-03-03", "2025-03-31"]
    assert res.xirr == pytest.approx(xr.xirr(flows, dates))
    assert xr.xnpv(res.xirr, flows, dates) == pytest.approx(0, abs=1e-6)
    assert res.xirr > 0  # NAV ended where it began, but the dip bought cheap units


def test_sip_on_a_flat_nav_returns_zero():
    days = pd.date_range("2024-01-01", "2024-12-31", freq="D")
    res = xr.sip_outcome(pd.Series(10.0, index=days), "2024-01", 12)
    assert res.invested == res.value == 120_000
    assert res.xirr == pytest.approx(0, abs=1e-9)


def test_sip_needs_a_nav_near_each_instalment():
    s = navs({"2025-01-01": 10.0, "2025-02-20": 11.0})
    with pytest.raises(ValueError, match="no NAV within 7 days of 2025-02-01"):
        xr.sip_purchases(s, "2025-01", 2)
