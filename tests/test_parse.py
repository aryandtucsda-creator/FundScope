"""The scheme-name parser, on real AMFI names from different eras."""

import pytest

from fundscope.metadata.parse import normalise_option, normalise_plan, option_group, parse_name

CASES = [
    # name, fund_name, plan, option, idcw_frequency
    ("HDFC Large Cap Fund - Growth Option - Direct Plan", "HDFC Large Cap Fund", "direct",
     "growth", None),
    ("ABN AMRO  Monthly Income Plan-Regular Plan-Monthly Dividend Option",
     "ABN AMRO Monthly Income Plan", "regular", "idcw", "monthly"),
    ("Franklin India Prima Fund Growth", "Franklin India Prima Fund", "regular", "growth", None),
    ("Aditya Birla Sun Life MIP II - Savings 5 Plan - Monthly Dividend - Direct Plan",
     "Aditya Birla Sun Life MIP II - Savings 5 Plan", "direct", "idcw", "monthly"),
    ("Axis Bluechip Fund - Direct Plan - IDCW Payout", "Axis Bluechip Fund", "direct",
     "idcw_payout", None),
    ("Quant Small Cap Fund - IDCW Option - Regular Plan - Reinvestment", "Quant Small Cap Fund",
     "regular", "idcw_reinvest", None),
    ("SBI Large & Midcap Fund-Direct Plan -Growth", "SBI Large & Midcap Fund", "direct",
     "growth", None),
    ("Aditya Birla Sun Life Multi-Cap Fund", "Aditya Birla Sun Life Multi-Cap Fund", "regular",
     "unknown", None),
    ("Nippon India Growth Fund - Growth Plan - Bonus Option", "Nippon India Growth Fund",
     "regular", "bonus", None),
    ("SBI Arbitrage Opportunities Fund - Direct Plan - Gr", "SBI Arbitrage Opportunities Fund",
     "direct", "growth", None),
    ("Franklin India Money Market Fund Wkly IDCW R", "Franklin India Money Market Fund",
     "regular", "idcw", "weekly"),
    ("ITI Dynamic Term Fund - Direct Plan - Monthly IDCWOption", "ITI Dynamic Term Fund",
     "direct", "idcw", "monthly"),
    ("IDFC FTP S -90(728 Days)_Direct Plan_Growth", "IDFC FTP S -90(728 Days)", "direct",
     "growth", None),
    ("ICICI Prudential FMP Series 82 - 1223 Days Plan B - Direct Plan Cumulative",
     "ICICI Prudential FMP Series 82 - 1223 Days Plan B", "direct", "growth", None),
]  # fmt: skip


@pytest.mark.parametrize(("name", "fund", "plan", "option", "freq"), CASES)
def test_parse_name(name, fund, plan, option, freq):
    p = parse_name(name)
    assert (p.fund_name, p.plan, p.option, p.idcw_frequency) == (fund, plan, option, freq)


def test_legacy_share_class():
    p = parse_name("ABN AMRO Short Term Income Fund-Institutional Plus Plan-Weekly Dividend Option")
    assert p.legacy_class == "institutional" and p.idcw_frequency == "weekly"
    assert parse_name("X Fund - Super Institutional Plan - Growth").legacy_class == (
        "super_institutional"
    )


@pytest.mark.parametrize(
    ("amfi_option", "expected"),
    [
        ("GROWTH", ("growth", None)),
        ("IDCW Payout", ("idcw_payout", None)),
        ("IDCW-Re-investment", ("idcw_reinvest", None)),
        ("Monthly IDCW Option", ("idcw", "monthly")),
        ("Payout of Income Distribution cum capital withdrawal option", ("idcw_payout", None)),
        ("Half Yearly IDCW", ("idcw", "half_yearly")),
        ("Bonus Option", ("bonus", None)),
        ("Flexi Option", ("unknown", None)),
        (None, ("unknown", None)),
    ],
)
def test_normalise_option_reads_amfi_column(amfi_option, expected):
    assert normalise_option(amfi_option) == expected


def test_normalise_plan_and_group():
    assert normalise_plan("Direct Plan") == "direct"
    assert normalise_plan("Regular Plan") == "regular"
    assert normalise_plan(None) is None
    assert option_group("idcw_payout") == "idcw" and option_group("growth") == "growth"
