# FundScope warehouse (dbt + DuckDB)

Built by `fundscope build`, which points dbt at `data/` and runs `dbt build`: the seeds,
every model and all 108 data tests, in dependency order. About 1.5 minutes on the full
data (37.5 M NAV rows); the result is one file, `data/warehouse/fundscope.duckdb` (~550 MB).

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
models/audit/     (tables)      audit_row_counts, audit_match_rates, qa_nav_large_moves
macros/cleaning.sql             NAV-text, ISIN and fund-name cleaning rules
tests/generic/                  unique_combination_of_columns, expression_is_true
tests/*.sql                     cross-table checks (row counts survive, trading days...)
```

Schemas in the DuckDB file: `seeds`, `staging`, `core`, `intermediate`, `audit`.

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
(400-day window, 0.2 % daily tolerance, 90 % of days tracking) and TER rename linking.
