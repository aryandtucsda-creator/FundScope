# Decisions

One line per decision, newest last. Don't re-argue these without a new reason.

- 2026-12-16 — Build FundScope first, NyayaLens second: data analytics internships are the earliest target, and NyayaLens benefits from finishing the December ML module.
- 2026-12-16 — Aryan builds first and learns the internals later; LEARN.md tracks what to study.
- 2026-12-16 — Code lives in C:\Users\L340\Projects\FundScope, outside OneDrive, so large data files never sync.
- 2026-12-16 — Warehouse is DuckDB + dbt: the standard analytics-engineering stack, free, runs on a laptop.
- 2026-12-16 — Benchmark for each active fund is an index fund of the same category: no separate index data needed, and it is what an investor could actually have bought instead.
- 2026-12-16 — Dashboard is static HTML on GitHub Pages (free live link, preferred light/serif/green-heatmap style); a Power BI version comes in Stage 4.
- 2026-12-17 — FundScope is one project with two layers: Analytics (data analytics) and Risk Lab (ML). Not two separate projects.
- 2026-12-17 — Mutual funds only, no individual stocks; other assets are represented by gold, gilt, sector and international funds.
- 2026-12-17 — No return forecasting. Risk Lab explains history (Panic Check, FOMO Check) and never gives buy/sell calls; the app is free.
- 2026-12-17 — Build order: FundScope Analytics → NyayaLens core → FundScope Risk Lab.
- 2026-12-17 — Primary NAV source is the historical-mf-data SQLite release (verified: daily releases, ~383 MB compressed, MIT). DuckDB reads it and converts it to Parquet.
- 2026-12-17 — One Python package with a single CLI (`fundscope ingest | build | export | all`), so Windows needs no Makefile.
- 2026-12-17 — Each build part ends with LEARN.md and INTERVIEW.md entries; one chat per part.
- 2026-12-17 — Project folder moved to C:\Users\L340\OneDrive\Desktop\FundScope (supersedes the Projects\FundScope line above). OneDrive storage is full, so it won't sync. The data folder location is a single setting in config.py: if OneDrive ever starts syncing, move data/ outside OneDrive.
- 2026-12-17 — CLI uses argparse (standard library) rather than Typer/Click: one fewer dependency, and `--help` is all we need.
- 2026-12-17 — `src/` layout with an editable install (`pip install -e .`): tests run against the installed package, which catches packaging mistakes early.
- 2026-12-17 — Data folder is `data/` by default and moves with the `FUNDSCOPE_DATA_DIR` environment variable, with no code change.
- 2026-12-17 — CI (lint + tests on every push) is a separate workflow from the nightly data refresh, so code checks stay fast.
- 2026-12-17 — Code is MIT-licensed, matching the main data source.
- 2026-12-17 — Use a plain venv with Python 3.13 instead of conda: every dependency (dbt-duckdb 1.12, DuckDB, PyArrow, pandas) has Windows wheels for 3.13, and CI already uses pip. `environment.yml` stays as an optional alternative.
- 2026-12-17 — SQLite → Parquet uses Python's built-in sqlite3 + PyArrow in 500k-row batches, not DuckDB's sqlite extension (supersedes "DuckDB reads it" above): no extension download at run time, explicit column types, ~90 s for 37.5 M rows is fine for a nightly job. DuckDB is used for profiling.
- 2026-12-17 — Raw layer stays faithful: values are not cleaned at ingest. The only change is splitting `nav` into a numeric `nav` and a text `nav_raw`, because SQLite can store text in a FLOAT column and Parquet needs one type per column.
- 2026-12-17 — Ingest is idempotent: it reads the release tag from GitHub's "latest" redirect and skips work when the stored manifest already has that tag (`--force` overrides). The decompressed 1.2 GB .db is deleted after conversion unless `--keep-db`.
- 2026-12-17 — Downloads and Parquet writes go to `.part` files and are renamed at the end, so an interrupted run never leaves a file that looks complete.
- 2026-12-17 — Scheme metadata comes from AMFI's raw daily reports kept in historical-mf-data's `data/` folder, not from AMFI's `NAVAll.txt`: they hold the same fields plus every closed scheme back to 2006, and GitHub is reachable from every machine we use (AMFI is not reachable from Claude's shell). `NAVAll.txt` is dropped.
- 2026-12-17 — Fetch ~440 of the ~7,500 daily reports: the last file of each month, plus each still-missing scheme's last (then first) NAV day. Every scheme with NAVs lands in a snapshot. Files are re-fetched only when their git blob SHA changes.
- 2026-12-17 — AMFI regenerates old reports with current names and categories (2006 files call HDFC Top 100 "HDFC Large Cap Fund - IDCW Option"). So categories are "last known", not point-in-time. `dim_scheme` becomes one row per scheme with its last known category (supersedes "SCD Type 2" in BLUEPRINT §5); the snapshots keep the label history for audit.
- 2026-12-17 — AMFI's three label generations (pre-2018 "Income/Growth", SEBI 2017 "Equity Scheme - …", AMFI 2025 "Equity Schemes - …") map to one canonical category through a hand-made seed, `transform/seeds/category_map.csv`, shared by Python and dbt. An unknown label is logged, never silently dropped.
- 2026-12-17 — Plan/option parsing is Python (`metadata/parse.py`), not dbt SQL (supersedes `int_scheme_parsed` in BLUEPRINT §5): regex rules are far easier to unit-test in pytest. AMFI's own Plan/Option columns (Aug 2025 on) win where present, and also serve as the answer key that scores the parser.
- 2026-12-17 — Derived Python outputs go to `data/interim/` (raw stays faithful, interim is derived, the warehouse is dbt's).
- 2026-12-17 — TER history comes from captn3m0's india-mutual-fund-ter-tracker (MIT, hourly git-scraped copy of AMFI's TER page): a bare clone (~10 MB) whose git log is the history. One snapshot per month (last commit of the UTC month). Both layouts kept (v1 to Mar 2026, v2 from Apr 2026). Needs `git` on PATH.
- 2026-12-17 — TER-to-scheme matching moves to P5, with direct/regular twins: both rest on the same normalised fund name.
- 2026-12-17 — Deleting the temporary `funds.db` retries for ~25 s and then only warns: the first laptop run hit WinError 32 (file held by antivirus/indexer after the explicit close), and a nightly job shouldn't fail over cleanup once the Parquet files are written.
