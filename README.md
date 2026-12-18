# FundScope

A self-updating report card for Indian mutual funds: do actively managed funds beat cheap index funds, and how much does the regular plan cost investors?

![CI](https://github.com/aryandtucsda-creator/FundScope/actions/workflows/ci.yml/badge.svg)

Work in progress — see `docs/SCOPE.md` for what it will do and `docs/STATUS.md` for where it stands.

## Quick start

```bat
py -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -e ".[dev,dbt]"
fundscope --help
fundscope info        # paths and installed versions
pytest -q
```

(Conda alternative: `conda env create -f environment.yml`.)

## Pipeline

| Command | What it does |
|---|---|
| `fundscope ingest` | download raw data into `data/raw` and build scheme metadata in `data/interim` (`--only nav\|amfi\|ter\|meta` runs one step) |
| `fundscope build` | build the DuckDB warehouse with dbt and run its 129 data tests (`--select`, `--docs`; see `transform/README.md`) |
| `fundscope export` | write the files the website reads |
| `fundscope all` | all three in order (what the nightly job runs) |

Raw data and the warehouse (`data/warehouse/fundscope.duckdb`, ~1.25 GB fresh) live in `data/` (never committed). To keep them elsewhere, set `FUNDSCOPE_DATA_DIR`. The DuckDB file grows a little with every rebuild; delete it and run `fundscope build` to compact it.

## Returns
`src/fundscope/metrics/` holds the reference return functions (daily and rolling CAGR, SIP + XIRR), tested against hand calculations; the warehouse computes the same numbers in SQL (`transform/models/marts/returns/`) and the tests check that both agree.

## Data
historical-mf-data and india-mutual-fund-ter-tracker by captn3m0 (both MIT), built from AMFI's public reports; mfapi.in. The TER step needs `git` on PATH.

*Analysis, not investment advice.* Code under the MIT licence.
