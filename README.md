# FundScope

A self-updating report card for Indian mutual funds: do actively managed funds beat cheap index funds, and how much does the regular plan cost investors?

![CI](https://github.com/aryandtucsda-creator/FundScope/actions/workflows/ci.yml/badge.svg)

Work in progress — see `docs/SCOPE.md` for what it will do and `docs/STATUS.md` for where it stands.

## Quick start

```bat
py -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -e ".[dev,dbt,analysis]"
fundscope --help
fundscope info        # paths and installed versions
pytest -q
```

(Conda alternative: `conda env create -f environment.yml`.)

## Pipeline

| Command | What it does |
|---|---|
| `fundscope ingest` | download raw data into `data/raw` and build scheme metadata in `data/interim` (`--only nav\|amfi\|ter\|meta` runs one step) |
| `fundscope build` | build the DuckDB warehouse with dbt and run its 160 data tests, then print the headline findings (`--select`, `--docs`; see `transform/README.md`) |
| `fundscope export` | write the files the website reads |
| `fundscope all` | all three in order (what the nightly job runs) |

Raw data and the warehouse (`data/warehouse/fundscope.duckdb`, ~1.25 GB fresh) live in `data/` (never committed). To keep them elsewhere, set `FUNDSCOPE_DATA_DIR`. The DuckDB file grows a little with every rebuild; delete it and run `fundscope build` to compact it.

## Returns
`src/fundscope/metrics/` holds the reference return functions (daily and rolling CAGR, SIP + XIRR), tested against hand calculations; the warehouse computes the same numbers in SQL (`transform/models/marts/returns/`) and the tests check that both agree.

## Findings so far (P7, data to 16 Dec 2026)
- **Active vs passive:** 41.5 % of large-cap regular plans beat the Nifty 50 index fund over 10-year windows once closed funds are counted (59.2 % if they are forgotten). Mid caps: about a third beat their index fund over 3 years.
- **Regular-plan cost:** a Rs 10,000 monthly SIP over the last 10 years ended Rs 1.64 lakh lower in the median active equity fund's regular plan than in its direct plan (6 % of the value, about 1.15 % a year).
- **Expense ratio vs returns:** within peer groups, costlier funds did not earn more.

Notebooks and charts: `analysis/`. Every number is recomputed by `fundscope build` (`findings.mart_headlines`).

## Data
historical-mf-data and india-mutual-fund-ter-tracker by captn3m0 (both MIT), built from AMFI's public reports; mfapi.in. The TER step needs `git` on PATH.

*Analysis, not investment advice.* Code under the MIT licence.
