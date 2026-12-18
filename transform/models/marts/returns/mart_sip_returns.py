"""Trailing SIP results with XIRR, one row per share class and window (P6).

A dbt *Python* model: SQL builds the cash flows (fact_sip_cashflows), and the yearly rate
needs root-finding, which SQL cannot do neatly. This model calls the same tested function
as the rest of the code base, fundscope.metrics.xirr.xirr_many, so there is one XIRR
implementation, covered by tests/test_metrics.py.
"""

import numpy as np
import pandas as pd


def model(dbt, session):
    dbt.config(materialized="table")
    from fundscope.metrics.xirr import DAYS_PER_YEAR, xirr_many

    flows = dbt.ref("fact_sip_cashflows").df()
    cols = [
        "scheme_code",
        "window_months",
        "end_month",
        "instalments",
        "first_buy_date",
        "value_date",
        "invested",
        "units",
        "value",
        "gain",
        "xirr",
    ]
    if flows.empty:
        return pd.DataFrame({c: pd.Series(dtype="float64") for c in cols})

    flows["flow_date"] = pd.to_datetime(flows["flow_date"])
    key = flows["scheme_code"].astype("int64") * 1000 + flows["window_months"].astype("int64")
    first = flows.groupby(key)["flow_date"].transform("min")
    years = (flows["flow_date"] - first).dt.days.to_numpy(dtype=float) / DAYS_PER_YEAR
    rates = xirr_many(key.to_numpy(), years, flows["amount"].to_numpy(dtype=float))

    buys = flows[flows["flow_type"] == "buy"]
    value = flows[flows["flow_type"] == "value"]
    out = (
        buys.groupby(["scheme_code", "window_months", "end_month"])
        .agg(
            instalments=("amount", "size"),
            first_buy_date=("flow_date", "min"),
            invested=("amount", lambda a: -a.sum()),
        )
        .reset_index()
        .merge(
            value[["scheme_code", "window_months", "flow_date", "units", "amount"]].rename(
                columns={"flow_date": "value_date", "amount": "value"}
            ),
            on=["scheme_code", "window_months"],
        )
    )
    out["gain"] = out["value"] - out["invested"]
    out_key = out["scheme_code"].astype("int64") * 1000 + out["window_months"].astype("int64")
    out["xirr"] = rates.reindex(out_key.to_numpy()).to_numpy()
    out["first_buy_date"] = out["first_buy_date"].dt.date
    out["value_date"] = pd.to_datetime(out["value_date"]).dt.date
    out["instalments"] = out["instalments"].astype(np.int64)
    return out[cols]
