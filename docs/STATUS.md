# Status

*Last updated: 17 Dec 2026*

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

- **P4 — dbt warehouse (built and tested 17 Dec; laptop run pending):** `fundscope build` runs `dbt build` on the ingest output — 1 seed, 6 staging views, 6 core tables (`dim_date`, `dim_amc`, `dim_category`, `dim_scheme`, `fact_nav_daily`, `fact_ter_monthly`), 2 audit tables, **67 data tests, all passing** on the full data (~75 s, 37.5 M NAV rows, warehouse ≈ 550 MB). Row counts print after every build. New: `--select`, `--docs`. 70 pytest tests, including a real dbt build on fixture data that now runs in CI. Findings in DATA_PROFILE.md (P4 section).

## Waiting on Aryan
- Run P4 on the laptop: `pip install -e ".[dev,dbt]"`, `pytest -q`, `fundscope build` (expect `PASS=82 WARN=0 ERROR=0`)
- Commit and push `P4: dbt warehouse`; check CI is green (it now installs dbt, so the first run takes a minute longer)

## Next
- **P5 — Matching** (BLUEPRINT.md §9): `int_twin_pairs` (direct ↔ regular on `fund_key` + AMC), `int_benchmark_map`, `int_ter_matched` (TER `fund_key` → schemes), [RL] proxy tags; tell merged from matured among `closed` schemes; equity funds with only the legacy "Growth" label

## Open questions carried forward
- 1,381 equity funds closed before 2018 only have AMFI's old "Growth" label (no large/mid/small). P5: infer sub-category from names (Bluechip, Top 100, Midcap…) or keep them out of category-level findings and say so.
- 1,594 schemes have no option in their name (mostly closed FMPs and ETFs; 397 are open-ended active funds). P6: treat a fund's only share class as growth-like, and detect IDCW payouts from NAV drops.
- TER is per fund (Regular and Direct columns), not per scheme code: P5 matches it by fund name (preview: 2,178 of 2,209 December names match exactly).
- TER history only starts April 2023, and SEBI changed what "Total TER" includes in April 2026 (average direct TER 0.46 % → 0.62 % overnight). Finding 4 must compare within one layout.

## Blockers
- None

## Notes
- An empty `data/` folder exists in the project (git-ignored, harmless).
- `transform/target/` and `transform/logs/` were first written by Claude's test run (git-ignored); the laptop's first `fundscope build` simply re-parses and overwrites them.
- dbt-duckdb keeps its DuckDB connection open until the process ends; `transform.py` closes it after each run. If a build ever says the file is locked, close any notebook or DB tool that has `fundscope.duckdb` open.
- `securities.type`: 0 = growth / IDCW payout ISIN, 1 = IDCW reinvestment ISIN (from the archive README; P2 open question closed).
