"""Point-to-point and rolling returns (P6).

These are the reference implementations: small, readable, unit-tested against hand
calculations. The warehouse computes the same numbers in SQL at scale
(transform/models/marts/returns/), and tests/test_transform.py checks that the SQL
and these functions agree on the fixture data.

Conventions (DECISIONS, 18 Dec 2026):
- a year is 365 days, as in AMFI performance disclosures and Excel's XIRR;
- CAGR uses the actual days between the two NAV dates;
- rolling windows sit on a month-end grid: the price for a month is the last NAV on or
  before the month end, and only if it is at most `max_stale_days` old.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

DAYS_PER_YEAR = 365
MAX_STALE_DAYS = 7


def _as_series(nav: pd.Series) -> pd.Series:
    """Sorted by date, with a DatetimeIndex, NaNs dropped."""
    s = nav.dropna().copy()
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def simple_returns(nav: pd.Series) -> pd.Series:
    """NAV(t) / NAV(t-1) - 1 between consecutive NAVs (the first value is NaN)."""
    s = _as_series(nav)
    return s / s.shift(1) - 1


def log_returns(nav: pd.Series) -> pd.Series:
    """ln(NAV(t) / NAV(t-1)): log returns add up over time, so ln(end/start) = their sum."""
    s = _as_series(nav)
    return np.log(s / s.shift(1))


def annualise(total_return: float, days: float, days_per_year: int = DAYS_PER_YEAR) -> float:
    """Turn a total return over `days` into a yearly compound rate."""
    if days <= 0:
        raise ValueError("days must be positive")
    if total_return <= -1:
        return -1.0
    return math.exp(math.log1p(total_return) * days_per_year / days) - 1


def cagr(
    start_value: float, end_value: float, days: float, days_per_year: int = DAYS_PER_YEAR
) -> float:
    """Compound annual growth rate: (end / start) ** (days_per_year / days) - 1."""
    if start_value <= 0:
        raise ValueError("start_value must be positive")
    return annualise(end_value / start_value - 1, days, days_per_year)


def month_end_prices(nav: pd.Series, max_stale_days: int = MAX_STALE_DAYS) -> pd.DataFrame:
    """One row per calendar month: the last NAV on or before the month end.

    Columns: price_date, price, fresh (price_date within `max_stale_days` of the month
    end). Months with no NAV at all have no row. Index: month start (Timestamp).
    """
    s = _as_series(nav)
    frame = pd.DataFrame({"price": s.values, "price_date": s.index}, index=s.index)
    month = s.index.to_period("M")
    last = frame.groupby(month).tail(1).copy()
    last.index = last.index.to_period("M").to_timestamp()
    month_end = pd.Series(last.index + pd.offsets.MonthEnd(0), index=last.index)
    last["fresh"] = (month_end - last["price_date"]).dt.days <= max_stale_days
    return last[["price_date", "price", "fresh"]]


def rolling_cagr(
    nav: pd.Series,
    months: int,
    *,
    max_stale_days: int = MAX_STALE_DAYS,
    days_per_year: int = DAYS_PER_YEAR,
) -> pd.DataFrame:
    """CAGR for every window of `months` months on the month-end grid.

    A window starts at one month end and ends `months` month ends later; both prices
    must be fresh. Returns one row per window, indexed by start month, with start_date,
    end_date, total_return and cagr (annualised over the actual days between NAV dates).
    """
    prices = month_end_prices(nav, max_stale_days)
    prices = prices[prices["fresh"]]
    ends = prices.copy()
    ends.index = ends.index - pd.DateOffset(months=months)
    joined = prices.merge(
        ends, how="inner", left_index=True, right_index=True, suffixes=("_start", "_end")
    )
    days = (joined["price_date_end"] - joined["price_date_start"]).dt.days
    total = joined["price_end"] / joined["price_start"] - 1
    out = pd.DataFrame(
        {
            "start_date": joined["price_date_start"],
            "end_date": joined["price_date_end"],
            "total_return": total,
            "cagr": [annualise(t, d, days_per_year) for t, d in zip(total, days, strict=True)],
        },
        index=joined.index,
    )
    out.index.name = "start_month"
    return out
