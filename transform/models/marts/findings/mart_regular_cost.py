"""Finding 2: what the regular plan costs, one row per twin pair and SIP window (P7).

The same monthly SIP in both plans of one fund (fact_regular_cost_cashflows): the direct
plan's value minus the regular plan's value is the price of buying through a distributor,
in rupees. XIRR for each leg comes from the same tested function as mart_sip_returns,
fundscope.metrics.xirr.xirr_many, so there is still one XIRR implementation.
"""

import numpy as np
import pandas as pd

KEY = ["direct_code", "window_months", "is_full"]
COLUMNS = [
    "direct_code",
    "regular_code",
    "fund_name",
    "amc_name",
    "asset_class",
    "effective_category",
    "vehicle",
    "window_months",
    "is_full",
    "end_month",
    "first_buy_date",
    "value_date",
    "instalments",
    "invested",
    "value_direct",
    "value_regular",
    "gap_rupees",
    "gap_share",
    "xirr_direct",
    "xirr_regular",
    "xirr_gap",
]


def model(dbt, session):
    dbt.config(materialized="table")
    from fundscope.metrics.xirr import DAYS_PER_YEAR, xirr_many

    flows = dbt.ref("fact_regular_cost_cashflows").df()
    if flows.empty:
        return pd.DataFrame({c: pd.Series(dtype="float64") for c in COLUMNS})
    pairs = dbt.ref("dim_regular_cost_pair").df()

    flows["flow_date"] = pd.to_datetime(flows["flow_date"])
    series = flows.groupby([*KEY, "leg"], sort=False).ngroup().to_numpy()
    first = flows.groupby(series)["flow_date"].transform("min")
    years = (flows["flow_date"] - first).dt.days.to_numpy(dtype=float) / DAYS_PER_YEAR
    rates = xirr_many(series, years, flows["amount"].to_numpy(dtype=float))
    flows["xirr"] = rates.reindex(series).to_numpy()

    buys = flows[flows["flow_type"] == "buy"]
    value = flows[flows["flow_type"] == "value"]
    per_leg = (
        buys.groupby([*KEY, "leg"])
        .agg(
            end_month=("end_month", "first"),
            instalments=("amount", "size"),
            first_buy_date=("flow_date", "min"),
            invested=("amount", lambda a: -a.sum()),
        )
        .join(value.set_index([*KEY, "leg"])[["flow_date", "amount", "xirr"]])
        .rename(columns={"flow_date": "value_date", "amount": "value"})
        .reset_index()
    )
    wide = per_leg.pivot(index=KEY, columns="leg")
    out = pd.DataFrame(
        {
            "end_month": wide[("end_month", "direct")],
            "first_buy_date": wide[("first_buy_date", "direct")].dt.date,
            # the two legs are valued on their own last NAV dates (usually the same day)
            "value_date": pd.to_datetime(wide[("value_date", "direct")]).dt.date,
            "instalments": wide[("instalments", "direct")].astype(np.int64),
            "invested": wide[("invested", "direct")].astype(float),
            "value_direct": wide[("value", "direct")].astype(float),
            "value_regular": wide[("value", "regular")].astype(float),
            "xirr_direct": wide[("xirr", "direct")].astype(float),
            "xirr_regular": wide[("xirr", "regular")].astype(float),
        }
    ).reset_index()
    out["gap_rupees"] = out["value_direct"] - out["value_regular"]
    out["gap_share"] = out["gap_rupees"] / out["value_direct"]
    out["xirr_gap"] = out["xirr_direct"] - out["xirr_regular"]
    attrs = pairs[
        [
            "direct_code",
            "regular_code",
            "fund_name",
            "amc_name",
            "asset_class",
            "effective_category",
            "vehicle",
        ]
    ]
    out = out.merge(attrs, on="direct_code", how="left")
    out["window_months"] = out["window_months"].astype(np.int64)
    return out[COLUMNS]
