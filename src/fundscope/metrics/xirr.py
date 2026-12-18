"""SIP simulation and XIRR (P6).

XIRR is the yearly rate r that makes the present value of a series of dated cash flows
zero:   sum_i  amount_i / (1 + r) ** (days_i / 365)  =  0
(money paid in is negative, money taken out - or the final value - is positive). It is
what Excel's XIRR returns and what fund factsheets quote as "SIP returns".

There is no formula for r, so it is found numerically: Newton's method (fast, uses the
derivative) with a bisection fallback (slow, but cannot fail once the root is bracketed).

`xirr_many` solves thousands of series at once with numpy; the warehouse uses it in the
dbt Python model `mart_sip_returns`.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

DAYS_PER_YEAR = 365
# The search range for r: -99.99 % to +100,000 % a year.
LOW, HIGH = -0.9999, 1000.0


def _years(dates: Sequence) -> np.ndarray:
    d = pd.to_datetime(pd.Series(list(dates)))
    return ((d - d.min()).dt.days / DAYS_PER_YEAR).to_numpy(dtype=float)


def xnpv(rate: float, amounts: Sequence[float], dates: Sequence) -> float:
    """Net present value of dated cash flows, discounted to the first date."""
    if rate <= -1:
        raise ValueError("rate must be above -100 %")
    t = _years(dates)
    return float(np.sum(np.asarray(amounts, dtype=float) / (1 + rate) ** t))


def xirr(
    amounts: Sequence[float],
    dates: Sequence,
    *,
    guess: float = 0.1,
    tol: float = 1e-10,
    max_iter: int = 100,
) -> float:
    """The rate that makes xnpv zero. Raises ValueError if the flows have no sign change."""
    a = np.asarray(amounts, dtype=float)
    if len(a) != len(dates) or len(a) < 2:
        raise ValueError("need at least two cash flows, one per date")
    if not (a.min() < 0 < a.max()):
        raise ValueError("cash flows need both a payment and a receipt")
    t = _years(dates)

    def f(r: float) -> float:
        return float(np.sum(a / (1 + r) ** t))

    def df(r: float) -> float:
        return float(np.sum(-t * a / (1 + r) ** (t + 1)))

    r = guess
    for _ in range(max_iter):
        fr, dfr = f(r), df(r)
        if dfr == 0 or not np.isfinite(fr):
            break
        step = fr / dfr
        nxt = r - step
        if not (LOW < nxt < HIGH):
            break
        r = nxt
        if abs(step) < tol:
            return r
    return _bisect(f, tol)


def _bisect(f, tol: float) -> float:
    lo, hi = LOW, HIGH
    flo = f(lo)
    if flo * f(hi) > 0:
        raise ValueError("XIRR has no root between -99.99 % and +100,000 %")
    for _ in range(300):
        mid = (lo + hi) / 2
        fm = f(mid)
        if abs(fm) < 1e-12 or (hi - lo) / 2 < tol:
            return mid
        if (fm < 0) == (flo < 0):
            lo, flo = mid, fm
        else:
            hi = mid
    return (lo + hi) / 2


def xirr_many(
    keys: np.ndarray, years: np.ndarray, amounts: np.ndarray, *, tol: float = 1e-9
) -> pd.Series:
    """XIRR for many cash-flow series at once.

    keys: series id per flow; years: time of each flow in years from that series' first
    flow; amounts: signed cash flows. Returns a Series of rates indexed by key (NaN where
    a series has no sign change). Newton steps for all series together, then bisection
    for any series Newton did not settle.
    """
    frame = pd.DataFrame({"k": keys, "t": years, "a": amounts})
    codes, uniq = pd.factorize(frame["k"], sort=True)
    n = len(uniq)
    t = frame["t"].to_numpy(dtype=float)
    a = frame["a"].to_numpy(dtype=float)

    def sums(values: np.ndarray) -> np.ndarray:
        return np.bincount(codes, weights=values, minlength=n)

    has_root = (sums((a < 0).astype(float)) > 0) & (sums((a > 0).astype(float)) > 0)
    r = np.full(n, 0.1)
    done = ~has_root
    for _ in range(60):
        rr = r[codes]
        disc = (1 + rr) ** -t
        f = sums(a * disc)
        dfv = sums(-t * a * disc / (1 + rr))
        with np.errstate(divide="ignore", invalid="ignore"):
            step = np.where(done | (dfv == 0), 0.0, f / dfv)
        nxt = r - step
        bad = ~np.isfinite(nxt) | (nxt <= LOW) | (nxt >= HIGH)
        nxt = np.where(bad, r, nxt)
        done |= bad
        done |= np.abs(step) < tol
        r = nxt
        if done.all():
            break
    # series Newton could not settle (or that jumped out of range): bisect one by one
    out = pd.Series(np.where(has_root, r, np.nan), index=uniq)
    rr = r[codes]
    residual = np.abs(sums(a * (1 + rr) ** -t))
    scale = sums(np.abs(a))
    unsettled = has_root & ~(residual <= 1e-7 * np.maximum(scale, 1.0))
    for i in np.flatnonzero(unsettled):
        mask = codes == i
        ai, ti = a[mask], t[mask]
        out.iloc[i] = _bisect(lambda x, ai=ai, ti=ti: float(np.sum(ai / (1 + x) ** ti)), tol)
    return out


@dataclass(frozen=True)
class SipResult:
    instalments: int
    invested: float
    units: float
    value: float
    end_date: dt.date
    xirr: float

    @property
    def gain(self) -> float:
        return self.value - self.invested


def sip_purchases(
    nav: pd.Series,
    first_month: str | pd.Timestamp,
    months: int,
    amount: float = 10_000.0,
    max_delay_days: int = 7,
) -> pd.DataFrame:
    """Monthly purchases on the first NAV on or after the 1st of each month.

    This is how an AMC processes a SIP dated the 1st: at that day's NAV, or the next
    one if markets were shut. A month whose first NAV comes more than `max_delay_days`
    after the 1st (the fund had not launched, or had stopped) raises ValueError.
    Returns columns date, nav, amount, units.
    """
    s = nav.dropna().sort_index()
    s.index = pd.to_datetime(s.index)
    start = pd.Timestamp(first_month).to_period("M").to_timestamp()
    rows = []
    for i in range(months):
        day1 = start + pd.DateOffset(months=i)
        after = s[s.index >= day1]
        if after.empty or (after.index[0] - day1).days > max_delay_days:
            raise ValueError(f"no NAV within {max_delay_days} days of {day1.date()}")
        d, p = after.index[0], float(after.iloc[0])
        rows.append((d, p, amount, amount / p))
    return pd.DataFrame(rows, columns=["date", "nav", "amount", "units"])


def sip_outcome(
    nav: pd.Series,
    first_month: str | pd.Timestamp,
    months: int,
    amount: float = 10_000.0,
    value_date: str | pd.Timestamp | None = None,
) -> SipResult:
    """Simulate a monthly SIP and value it at `value_date` (default: the end of the last
    instalment's month, using the last NAV on or before it)."""
    buys = sip_purchases(nav, first_month, months, amount)
    s = nav.dropna().sort_index()
    s.index = pd.to_datetime(s.index)
    if value_date is None:
        value_date = buys["date"].iloc[-1] + pd.offsets.MonthEnd(0)
    held = s[s.index <= pd.Timestamp(value_date)]
    end_date, end_nav = held.index[-1], float(held.iloc[-1])
    units = float(buys["units"].sum())
    value = units * end_nav
    flows = [-x for x in buys["amount"]] + [value]
    dates = list(buys["date"]) + [end_date]
    return SipResult(
        instalments=months,
        invested=float(buys["amount"].sum()),
        units=units,
        value=value,
        end_date=end_date.date(),
        xirr=xirr(flows, dates),
    )
