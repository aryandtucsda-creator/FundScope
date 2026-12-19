"""The arithmetic behind the P7 findings, as small reference functions.

The warehouse computes the findings in SQL at scale (transform/models/marts/findings/);
these functions say the same thing in a few lines each, are tested against numbers worked
out by hand (tests/test_findings.py), and the SQL marts are checked against them on the CI
fixture data (tests/test_transform.py).

Finding 1  share_beating    SPIVA-style share of funds beating a benchmark in one window
Finding 2  twin_sip_gap     the same SIP in a fund's direct and regular plans
TER        spearman         rank correlation, ties given their average rank
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from fundscope.metrics.xirr import SipResult, sip_outcome


@dataclass(frozen=True)
class Scorecard:
    n_funds: int  # alive at the start of the window
    n_survived: int  # still publishing at the end
    n_beat: int  # survived and beat the benchmark

    @property
    def share_beating(self) -> float:
        """Survivorship-corrected: a fund that closed counts as not beating."""
        return self.n_beat / self.n_funds

    @property
    def share_beating_survivors_only(self) -> float | None:
        """What a study that forgets the closed funds would report."""
        return self.n_beat / self.n_survived if self.n_survived else None

    @property
    def survival_rate(self) -> float:
        return self.n_survived / self.n_funds


def share_beating(fund_cagrs: Sequence[float | None], benchmark_cagr: float) -> Scorecard:
    """Score one window. `fund_cagrs` has one entry per fund alive at the start: its CAGR
    over the window, or None if it closed before the end. Beating means a strictly higher
    CAGR than the benchmark's."""
    if not fund_cagrs:
        raise ValueError("no funds in the window")
    survived = [c for c in fund_cagrs if c is not None]
    return Scorecard(
        n_funds=len(fund_cagrs),
        n_survived=len(survived),
        n_beat=sum(c > benchmark_cagr for c in survived),
    )


@dataclass(frozen=True)
class TwinGap:
    direct: SipResult
    regular: SipResult

    @property
    def gap_rupees(self) -> float:
        """What buying the regular plan cost: direct value minus regular value."""
        return self.direct.value - self.regular.value

    @property
    def gap_share(self) -> float:
        return self.gap_rupees / self.direct.value

    @property
    def xirr_gap(self) -> float:
        return self.direct.xirr - self.regular.xirr


def twin_sip_gap(
    direct_nav: pd.Series,
    regular_nav: pd.Series,
    first_month: str | pd.Timestamp,
    months: int,
    amount: float = 10_000.0,
    value_date: str | pd.Timestamp | None = None,
) -> TwinGap:
    """Run the same monthly SIP in both plans of one fund and value both on the same day."""
    if value_date is None:
        value_date = (
            pd.Timestamp(first_month) + pd.DateOffset(months=months - 1) + pd.offsets.MonthEnd(0)
        )
    return TwinGap(
        direct=sip_outcome(direct_nav, first_month, months, amount, value_date=value_date),
        regular=sip_outcome(regular_nav, first_month, months, amount, value_date=value_date),
    )


def spearman(x: Sequence[float], y: Sequence[float]) -> float:
    """Spearman's rank correlation: Pearson's correlation of the ranks, where tied values
    share the average of the ranks they span (1, 2.5, 2.5, 4)."""
    rx = pd.Series(x, dtype=float).rank(method="average").to_numpy()
    ry = pd.Series(y, dtype=float).rank(method="average").to_numpy()
    if len(rx) != len(ry):
        raise ValueError("x and y differ in length")
    if len(rx) < 2 or rx.std() == 0 or ry.std() == 0:
        return float("nan")
    return float(np.corrcoef(rx, ry)[0, 1])


__all__ = ["Scorecard", "TwinGap", "share_beating", "spearman", "twin_sip_gap"]
