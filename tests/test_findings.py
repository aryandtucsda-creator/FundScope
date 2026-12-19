"""The P7 finding arithmetic against numbers worked out by hand.

As in test_metrics.py, each expected value is written as the arithmetic that produces it.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from fundscope.metrics import findings as fd

# ---------- Finding 1: share beating, survivorship-corrected ----------


def test_closed_funds_stay_in_the_denominator():
    # four funds at the start, benchmark 10 %: two beat it, one trails, one closed
    card = fd.share_beating([0.12, 0.08, None, 0.15], benchmark_cagr=0.10)
    assert (card.n_funds, card.n_survived, card.n_beat) == (4, 3, 2)
    assert card.share_beating == pytest.approx(2 / 4)
    assert card.share_beating_survivors_only == pytest.approx(2 / 3)  # the biased number
    assert card.survival_rate == pytest.approx(3 / 4)


def test_a_tie_is_not_a_win():
    card = fd.share_beating([0.10, 0.1000001], benchmark_cagr=0.10)
    assert card.n_beat == 1


def test_a_window_where_every_fund_closed():
    card = fd.share_beating([None, None], benchmark_cagr=0.05)
    assert card.share_beating == 0
    assert card.share_beating_survivors_only is None


def test_an_empty_window_is_an_error():
    with pytest.raises(ValueError):
        fd.share_beating([], benchmark_cagr=0.05)


# ---------- Finding 2: the same SIP in both plans ----------


def test_twin_gap_on_a_two_month_sip():
    # Rs 10,000 on 1 Jan and 3 Feb (1 Feb 2025 was a Saturday) at NAV 10 in both plans:
    # 1,000 + 1,000 = 2,000 units each. On 28 Feb direct is at 11.0, regular at 10.5.
    direct = pd.Series({"2025-01-01": 10.0, "2025-02-03": 10.0, "2025-02-28": 11.0})
    regular = pd.Series({"2025-01-01": 10.0, "2025-02-03": 10.0, "2025-02-28": 10.5})
    gap = fd.twin_sip_gap(direct, regular, "2025-01", months=2)
    assert gap.direct.units == pytest.approx(2_000)
    assert gap.direct.value == pytest.approx(2_000 * 11.0)  # 22,000
    assert gap.regular.value == pytest.approx(2_000 * 10.5)  # 21,000
    assert gap.gap_rupees == pytest.approx(1_000)
    assert gap.gap_share == pytest.approx(1_000 / 22_000)
    assert gap.direct.invested == gap.regular.invested == 20_000
    assert gap.xirr_gap > 0


def test_identical_plans_cost_nothing():
    nav = pd.Series({"2025-01-01": 10.0, "2025-02-03": 12.5, "2025-03-03": 8.0, "2025-03-31": 10.0})
    gap = fd.twin_sip_gap(nav, nav.copy(), "2025-01", months=3)
    assert gap.gap_rupees == 0
    assert gap.xirr_gap == 0


def test_a_fee_gap_shows_up_as_a_return_gap():
    # Both plans hold the same portfolio, growing 12 % a year; regular pays 1 % a year
    # more in fees. Over a 3-year SIP the XIRR gap is close to the fee gap.
    days = pd.date_range("2022-01-01", "2024-12-31", freq="D")
    t = (days - days[0]).days / 365
    direct = pd.Series([10 * math.exp(math.log(1.12) * x) for x in t], index=days)
    regular = pd.Series([10 * math.exp((math.log(1.12) - 0.01) * x) for x in t], index=days)
    gap = fd.twin_sip_gap(direct, regular, "2022-01", months=36)
    assert gap.gap_rupees > 0
    assert gap.xirr_gap == pytest.approx(0.0112, abs=0.0005)  # 1 % in log terms at 12 %


# ---------- TER vs returns: Spearman's rho ----------


def test_spearman_by_hand():
    # ranks (1, 2, 3, 4) vs (1, 3, 2, 4): sum of squared rank gaps 2, so
    # rho = 1 - 6 * 2 / (4 * (16 - 1)) = 0.8
    assert fd.spearman([1, 2, 3, 4], [10, 30, 20, 40]) == pytest.approx(0.8)
    assert fd.spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1)


def test_spearman_gives_ties_their_average_rank():
    # x ranks: 1, 2.5, 2.5, 4 ; y ranks: 1, 2, 3, 4
    rx, ry = [1, 2.5, 2.5, 4], [1, 2, 3, 4]
    mx, my = sum(rx) / 4, sum(ry) / 4
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    var_x = sum((a - mx) ** 2 for a in rx)
    var_y = sum((b - my) ** 2 for b in ry)
    want = cov / math.sqrt(var_x * var_y)
    assert fd.spearman([0.5, 1.0, 1.0, 2.0], [5, 6, 7, 8]) == pytest.approx(want)


def test_spearman_of_a_constant_is_undefined():
    assert math.isnan(fd.spearman([1, 1, 1], [1, 2, 3]))
