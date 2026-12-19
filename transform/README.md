# FundScope warehouse (dbt + DuckDB)

Built by `fundscope build`, which points dbt at `data/` and runs `dbt build`: the seeds,
every model and all 160 data tests, in dependency order. About 2 minutes on the full
data (37.5 M NAV rows); the result is one file, `data/warehouse/fundscope.duckdb` (~1.25 GB
when built fresh).

```
seeds/category_map.csv          AMFI label -> canonical category (shared with Python, P3)
seeds/index_catalog.csv         index -> name patterns of index funds tracking it (P5)
seeds/benchmark_rules.csv       category / sector theme -> index (P5)
seeds/legacy_category_rules.csv name words -> category for pre-2018 "Growth" funds (P5)
seeds/proxy_rules.csv           [RL] gold, gilt, sector, international tags (P5)
seeds/twin_spot_checks.csv      hand-checked direct-regular pairs (P5)
models/staging/   (views)       stg_nav, stg_schemes, stg_securities, stg_scheme_meta,
                                stg_amfi_daily, stg_ter    typed, cleaned, flagged
models/marts/core/ (tables)     dim_date, dim_amc, dim_category, dim_scheme,
                                fact_nav_daily, fact_ter_monthly
models/intermediate/ (tables)   int_scheme_enriched, int_twin_candidates, int_twin_pairs,
                                int_ter_fund_links, int_ter_matched, int_benchmark_funds,
                                int_benchmark_map, int_proxy_assets          matching (P5)
models/marts/returns/ (tables)  fact_return_daily, dim_return_basis, fact_nav_monthly,
                                mart_rolling_returns, fact_sip_cashflows,
                                mart_sip_returns (a dbt Python model: XIRR)  returns (P6)
models/marts/findings/ (tables) fact_active_vs_passive, mart_active_vs_passive,
                                dim_regular_cost_pair, fact_regular_cost_cashflows,
                                mart_regular_cost (Python: XIRR), mart_regular_cost_by_category,
                                fact_ter_vs_returns, mart_ter_vs_returns,
                                mart_headlines                               findings (P7)
models/audit/     (tables)      audit_row_counts, audit_match_rates, qa_nav_large_moves,
                                qa_return_anomalies
macros/cleaning.sql             NAV-text, ISIN and fund-name cleaning rules
tests/generic/                  unique_combination_of_columns, expression_is_true
tests/*.sql                     cross-table checks (row counts survive, trading days, the
                                P7 SIPs agree with P6's, twins' NAV gap = TER gap...)
```

Schemas in the DuckDB file: `seeds`, `staging`, `core`, `intermediate`, `returns`, `findings`, `audit`.

## Useful commands
```bat
fundscope build                          :: everything
fundscope build --select fact_nav_daily+ :: one model and everything downstream
fundscope build --docs                   :: also write the docs site (lineage graph)
dbt docs serve --project-dir transform --profiles-dir transform
```
Running `dbt` by hand works from inside `transform/` (the profile defaults to `../data`).

## Settings
| Environment variable | Default | Meaning |
|---|---|---|
| `FUNDSCOPE_DATA_DIR` | `../data` | where the Parquet inputs are (set by `fundscope build`) |
| `FUNDSCOPE_WAREHOUSE` | `../data/warehouse/fundscope.duckdb` | the DuckDB file |
| `FUNDSCOPE_DUCKDB_MEMORY` | `3GB` | DuckDB memory cap; it spills to disk beyond this |

Thresholds (`dbt_project.yml` → `vars`): large NAV move 20 %, live = NAV in the last
30 days, trading day = at least half the month's peak count of equity NAVs; twin matching
(400-day window, 0.2 % daily tolerance, 90 % of days tracking) and TER rename linking;
returns screening (spike, rebase, 20 % / 40 % outlier vs the market), month-end staleness
(7 days), rolling and SIP windows (12/36/60/120 months), the payout test (2.5 %/yr behind
a growth sibling) and the 365-day year; findings (P7): at least 5 funds per start month,
SIP windows for the regular-plan cost (3/5/10 years + the full run since 2013), the 0.5 %/yr
twin exclusion test, the TER check months (Apr 2023 - Mar 2026), and TER-vs-returns windows
(1 and 3 years) with at least 10 peers.
