# Learn later

Concepts used in each milestone, so later study is targeted. Format: **concept** — where it's used — why it matters.

## Stage 2 (setup decisions)
- **DuckDB** — the warehouse — an analytical database that runs SQL directly on large files, with no server to manage
- **dbt (data build tool)** — `transform/` — builds the pipeline as layered SQL models with tests; appears in many analytics-engineering job posts
- **Direct vs regular plans** — core question 2 — the regular plan pays a distributor commission through a higher expense ratio
- **Rolling returns** — core question 1 — returns measured over every possible N-year window, not from one lucky start date
- **GitHub Actions** — nightly refresh — free automation that runs scripts on GitHub's servers on a schedule

## P1 — Environment + skeleton
- **Conda environment (`environment.yml`)** — project setup — pins Python and libraries so the project runs the same on any machine; alternatives: venv + requirements.txt, uv, Poetry
- **`pyproject.toml`** — packaging — the modern single file for a Python project's metadata, dependencies and tool settings (replaces setup.py)
- **src layout + editable install** — `src/fundscope/` — code is imported as an installed package, so tests can't accidentally pass by importing loose files; `-e` means edits apply without reinstalling
- **Console script entry point** — `[project.scripts]` — how `fundscope` becomes a terminal command that calls `fundscope.cli:main`
- **argparse subcommands** — `cli.py` — one program with several verbs (`ingest`, `build`…), like `git commit` / `git push`
- **Configuration via environment variables** — `config.py` — settings change per machine without touching code (one of the "12-factor app" rules)
- **pytest fixtures** (`tmp_path`, `monkeypatch`, `capsys`, `caplog`) — `tests/` — temporary folders, fake environment variables, and captured output/logs for tests
- **Ruff** — lint + format — a fast linter and formatter replacing flake8, isort and black
- **GitHub Actions CI** — `.github/workflows/ci.yml` — every push is tested on a clean Linux machine; the badge in the README shows it
- **`.gitattributes` line endings** — Windows writes CRLF, Linux LF; normalising avoids whole-file diffs

## P2 — NAV archive ingest
- **Parquet** — `data/raw/nav_archive/*.parquet` — columnar file format: stores each column together and compresses it, so 1.2 GB of SQLite became 236 MB and analytical queries read only the columns they need; alternatives: CSV (no types, big), Feather/Arrow IPC (fast, less compression)
- **zstd (Zstandard) streaming decompression** — `decompress()` — reads and writes in 1 MB chunks, so memory stays flat however big the file
- **SQLite type affinity** — `nav` query — a column declared FLOAT can still hold text; `typeof()` shows what's really stored
- **Batching / `fetchmany`** — `_batches()` — process 37.5 M rows 500k at a time instead of loading everything into memory
- **Apache Arrow (PyArrow)** — record batches + ParquetWriter — the in-memory columnar format that pandas, DuckDB and Polars all share
- **Idempotent pipelines** — manifest + release tag — running the same step twice gives the same result and does no extra work; essential for scheduled jobs
- **Atomic writes (`.part` + rename)** — download, decompress, Parquet — a rename is all-or-nothing, so readers never see a half-written file
- **Data profiling** — `profile()` — row counts, ranges, nulls, duplicates and referential checks before modelling, so surprises show up early
- **HTTP redirects** — `resolve_latest()` — GitHub's `/releases/latest/download/…` answers with a 302 whose `Location` names the real release tag
- **Mocking in tests (`monkeypatch`)** — `test_run_end_to_end…` — replace the network call with a fake so tests run offline and fast

## P3 — Scheme metadata
- **Retroactive relabelling (restated history)** — `metadata/build.py` — a source can rewrite the past with today's values; always ask "is this value as of *then*, or as of *now*?" before using it for history. Test it with a known fact (a fund renamed in 2023 showing its new name in 2006)
- **Slowly changing dimensions (SCD Type 1 vs Type 2)** — `dim_scheme` (P4) — Type 1 overwrites with the latest value, Type 2 keeps one row per period. We dropped Type 2 because the source has no true point-in-time categories
- **Survivorship bias** — closed schemes in snapshots — funds that died are usually the losers; dropping them makes the survivors look better than the average investor's experience
- **Sampling a time series smartly** — month-end + gap-fill days — 440 of 7,558 files cover every scheme, because categories change rarely; the gap-fill step targets exactly the schemes a fixed sample misses
- **Content-addressed change detection (git blob SHA)** — `amfi_daily.run()` — a file's SHA changes only when its bytes change, so we re-download only corrected files
- **Git history as a dataset ("git scraping")** — `ingest/ter.py` — a scraper that commits a file every hour turns `git log` into a time series; `git show <sha>:data.csv` reads any past version
- **Bare git clone** — `tracker.git` — history only, no working files; enough for `log` and `show`
- **Seeds (dbt) / mapping tables** — `transform/seeds/category_map.csv` — small hand-maintained CSVs that are version-controlled and loaded like tables; ideal for code→label maps
- **Regex-based entity parsing** — `metadata/parse.py` — split, classify segments, peel suffixes; plus a fallback when the text has nothing to parse
- **Evaluating a heuristic against ground truth** — parser vs AMFI's Plan/Option columns — measure accuracy wherever the true answer exists; report it, and list the misses so they can be fixed (plan 99.1 %, option 98.7 %)
- **Granularity of evaluation** — `option_group` — score at the level that matters for the analysis (growth vs IDCW), not finer distinctions that don't change returns (payout vs reinvestment)
- **Concurrent downloads (ThreadPoolExecutor)** — `_fetch_all()` — network-bound work runs 8 requests at a time; Python threads are fine here because they wait on I/O, not CPU (the GIL)
- **Window functions with `QUALIFY` and `IGNORE NULLS`** — latest row per scheme — DuckDB's `QUALIFY row_number() … = 1` keeps one row per group without a subquery; `first_value(x IGNORE NULLS)` skips blanks
- **Testing with fakes** — `FakeSession`, a throwaway local git repo — tests exercise the real code paths with no network
