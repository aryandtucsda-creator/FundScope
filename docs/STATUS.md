# Status

*Last updated: 18 Dec 2026*

## Done
- Stage 1: idea chosen — FundScope first, then NyayaLens
- Stage 2: workflow, stack and milestones set (see BRIEF.md)
- Scope agreed for both projects (see SCOPE.md here and in NyayaLens)
- **P1 — Environment + skeleton (done 17 Dec):** venv on Python 3.13, `src/fundscope` package with CLI + config, 8 tests passing, CI green on GitHub. First commit `251afdf` pushed to github.com/aryandtucsda-creator/FundScope.

- **P2 — NAV archive ingest (done 17 Dec):** `ingest/nav_archive.py` downloads the daily release, decompresses it, writes `schemes`/`securities`/`nav` Parquet, profiles them and skips when already up to date. 16 tests passing. Tested on the real release: 37.5 M NAV rows, 37,858 schemes, 2006-04-01 → 2026-12-16 (see DATA_PROFILE.md).

  Laptop run matched the test run exactly (download 12 s, NAV conversion ~2.5 min). Fixed on the way: SQLite connection now closed explicitly (Windows file lock), progress lines every 5 M rows.

- **P3 — Scheme metadata (done 17 Dec; laptop run matched the test run exactly):** every one of the 37,858 schemes with NAVs now has AMC and category; plan for all, option for 96%. Three new steps under `fundscope ingest`:
  - `amfi` — 440 of AMFI's raw daily reports (month-ends + gap-fill days) → per-day Parquet snapshots tagged with AMC and category heading. 1st run ~90 s, then only changed files.
  - `ter` — TER history from the tracker's git history: 45 monthly snapshots, Apr 2023 → Dec 2026, 81k rows.
  - `meta` — `data/interim/scheme_meta.parquet`, one row per scheme. Name parser scored against AMFI's own columns: plan 99.1 %, option 98.7 % right (7,400+ schemes).
  59 tests passing. Details and caveats in DATA_PROFILE.md (P3 section).
  Fixed on the way: deleting the 1.2 GB `funds.db` now retries when Windows reports it locked (WinError 32 on one laptop run), then warns instead of crashing.

- **P4 — dbt warehouse (done 17 Dec; laptop build and push `bd55026` done):** `fundscope build` runs `dbt build` on the ingest output — 1 seed, 6 staging views, 6 core tables (`dim_date`, `dim_amc`, `dim_category`, `dim_scheme`, `fact_nav_daily`, `fact_ter_monthly`), 2 audit tables, **67 data tests, all passing** on the full data (~75 s, 37.5 M NAV rows, warehouse ≈ 550 MB). Row counts print after every build. New: `--select`, `--docs`. 70 pytest tests, including a real dbt build on fixture data that now runs in CI. Findings in DATA_PROFILE.md (P4 section).

- **P5 — Matching (done 18 Dec; laptop run matched the test run exactly — 74 tests, every match rate identical):** new `models/intermediate/` layer, 8 tables, +41 data tests (108 in all), ~15 s extra build time. 74 pytest tests.
  - **Twins** — `int_twin_candidates` → `int_twin_pairs`: same AMC + fund name + compatible option, then the NAVs decide (two share classes of one portfolio move together every day). **97.5 %** of live direct plans paired (94.5 % of closed); 94 % NAV-confirmed; strictly one-to-one. 11 hand-checked pairs in a seed must always match.
  - **TER → schemes** — `int_ter_fund_links` rebuilds each fund's chain of renames (NSDL code from Apr 2026, name + TER before), then `int_ter_matched` gives every share class its own monthly TER: **96.6 %** of 2023-25 fund-months matched (was ~70 % on exact names), 99.3 % of 2026.
  - **Benchmarks** — `index_catalog` + `benchmark_rules` seeds → `int_benchmark_funds` → `int_benchmark_map`: every active equity share class in a covered category has an index-fund benchmark (category index, sector index, or Nifty 500 for other themes).
  - **Category + closure** — `int_scheme_enriched`: 599 of 1,381 legacy "Growth" funds get a category from their names; closed schemes split into matured / share class closed / merged or wound up / segregated portfolio.
  - **[RL] proxies** — `int_proxy_assets`: 16 groups (gold, silver, gilt, 10-year gilt, US, global, 10 sectors), one representative series each.
  - `fundscope build` now also prints the match rates (`audit.audit_match_rates`). Details in DATA_PROFILE.md (P5).

## Waiting on Aryan
- Commit and push `P5: matching (twins, TER links, benchmarks, proxies)`; check CI is green

## Next
- **P6 — Returns engine** (BLUEPRINT.md §9): daily returns, rolling CAGR, SIP + XIRR, unit-tested against hand calculations. Decide how returns treat flagged large moves and IDCW share classes (use growth options for findings).

## Open questions carried forward
- **Benchmark history is short outside Large Cap (P7).** Index funds for Midcap 150, Smallcap 250 and Nifty 500 only start in Sep 2019 (LargeMidcap 250 Dec 2021, Multicap Aug 2024, most sector indices 2022-24). Large Cap has 2006 onwards. So 5- and 10-year "beat the benchmark" windows exist only for Large Cap. Options for P7: accept and say so; splice the Nifty 50 fund in as a broad-market proxy before 2019 (flagged); or add official NSE index (TRI) history if a source with permissive terms exists.
- 782 legacy "Growth" funds have names that say nothing about size (closed-ended series, "Opportunities", "Equity Fund"): they stay out of category findings (`category_source = unknown_legacy`) but stay in fund-level counts.
- 1,594 schemes have no option in their name (mostly closed FMPs and ETFs; 397 are open-ended active funds). P6: treat a fund's only share class as growth-like, and detect IDCW payouts from NAV drops.
- 1,885 TER fund-months (3.4 % of 2023-25) remain unmatched — mostly old names whose rename changed the TER by more than 0.15 points the same month. Finding 4 uses matched rows only; say so.
- 146 NAV-confirmed twins have direct trailing regular by over 0.5 %/yr (`direct_lags_regular`) — impossible for true twins over long windows; review in P6 when returns exist (likely IDCW payouts in the first 400 days).
- TER history only starts April 2023, and SEBI changed what "Total TER" includes in April 2026 (average direct TER 0.46 % → 0.62 % overnight). Finding 4 must compare within one layout.

## Blockers
- None

## Notes
- Claude tests builds in its own sandbox on a copy of the warehouse; your `fundscope.duckdb` is only changed by your own `fundscope build`.
- An empty `data/` folder exists in the project (git-ignored, harmless).
- `transform/target/` and `transform/logs/` were first written by Claude's test run (git-ignored); the laptop's first `fundscope build` simply re-parses and overwrites them.
- dbt-duckdb keeps its DuckDB connection open until the process ends; `transform.py` closes it after each run. If a build ever says the file is locked, close any notebook or DB tool that has `fundscope.duckdb` open.
- `securities.type`: 0 = growth / IDCW payout ISIN, 1 = IDCW reinvestment ISIN (from the archive README; P2 open question closed).
