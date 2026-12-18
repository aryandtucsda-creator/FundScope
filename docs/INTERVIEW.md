# Interview questions

Added at the end of every build part: likely questions, with the reasoning behind each answer.

## P1 — Environment + skeleton

**Q: Why package the project instead of keeping a folder of scripts?**
A package gives one installable unit with a single entry point (`fundscope all`), so the nightly job, the tests and a teammate all run exactly the same code. Scripts drift: each one handles paths and settings differently.

**Q: Why the src layout?**
With code in `src/`, Python can't import it from the working directory by accident; tests import the *installed* package. If packaging is broken (a missing file, a wrong entry point), tests fail locally instead of in production.

**Q: How does your pipeline find its data on different machines?**
All paths come from one `Settings` object in `config.py`. The data folder defaults to `data/` and can be moved with the `FUNDSCOPE_DATA_DIR` environment variable — same code on my laptop and in GitHub Actions.

**Q: Why conda and not plain pip/venv?**
Conda pins the Python version itself and installs compiled libraries (DuckDB, PyArrow) as ready-made binaries, which avoids build problems on Windows. dbt-duckdb comes from PyPI inside the same environment. For CI I use plain pip because it's faster on a fresh runner.

**Q: What does your CI check, and why separately from the nightly refresh?**
On every push: lint (Ruff), unit tests (pytest) and a CLI smoke test. It takes under a minute. The nightly job downloads hundreds of MB and rebuilds the warehouse — mixing the two would make every code check slow and let a data-source outage block code changes.

## P2 — NAV archive ingest

**Q: How big is your dataset and how do you load it?**
37.5 million daily NAVs for about 38,000 schemes from April 2006 to today. The source is a 383 MB zstd-compressed SQLite file published daily. I stream-decompress it, read each table in 500k-row batches, and write Parquet with zstd compression: 236 MB on disk, about 90 seconds end to end.

**Q: Why convert SQLite to Parquet instead of querying SQLite directly?**
SQLite is row-oriented and built for transactions; my workload is analytical — scanning a few columns over millions of rows. Parquet is columnar and typed, compresses about 5×, and DuckDB, pandas and Polars all read it natively. It also makes the raw layer immutable: dbt reads files, never a live database.

**Q: What happens if the nightly job runs twice, or crashes halfway?**
It's idempotent: it reads today's release tag from GitHub's redirect and does nothing if the manifest already has it. Every file is written to a `.part` temp file and renamed only when complete, so a crash leaves no half-file that looks valid, and the next run simply redoes the step.

**Q: The source README warns of invalid NAVs like '#N/A'. How did you handle them?**
I didn't clean them at ingest — the raw layer stays faithful. Because SQLite can store text in a FLOAT column, I split it into a numeric column and a text column so nothing is lost. Profiling showed zero such values in this release, but the checks stay in the pipeline so a bad future release is caught, not silently converted to nulls.

**Q: What did profiling tell you about the data?**
No duplicates, nulls or orphan scheme codes, and 626 schemes with no NAVs. The scheme count jumps from about 6,100 in 2012 to 10,500 in 2013 — that's SEBI introducing direct plans, when every fund added a direct twin. It then shrinks — closed-ended plans maturing and mergers after the 2017 recategorisation. That matters for survivorship bias: thousands of schemes no longer exist, and they must stay in the analysis.

## P3 — Scheme metadata

**Q: Where does your category data come from, and what did you find wrong with it?**
From AMFI's raw daily NAV reports, which carry a category heading and the fund house above each block of rows. Before trusting them for history I tested a known fact: HDFC Top 100 was renamed HDFC Large Cap Fund in 2023, yet the 2006 file already used the new name, with "IDCW", a term from 2021. So AMFI regenerates old reports with current metadata: the categories are last-known values, not point-in-time ones. I documented it and modelled `dim_scheme` as one row per scheme instead of pretending to have history.

**Q: How did you get metadata for schemes that closed years ago?**
Closed schemes aren't in today's scheme master, so I used the archive of daily reports. Downloading all 7,500 days (4.6 GB) wasn't needed: I took each month's last file, then for every scheme still unseen, the file for its own last NAV date. Closed-ended FMPs don't report every day, so a fixed sample alone missed 471 of them. 440 files (about 270 MB, 90 seconds) cover all 37,858 schemes with NAVs.

**Q: How do you know your name parser works?**
Since August 2025 AMFI publishes plan and option as separate columns, so for about 7,500 schemes I have both the old-style name and AMFI's answer. Scored on those, the parser gets plan right 99.1 % of the time and option 98.7 %. I score option at growth-vs-IDCW level, because payout and reinvestment share one NAV and don't change returns. The profile also lists sample misses, which is how I found abbreviations like "Gr" and "Wkly".

**Q: AMFI used three different category naming schemes. How do you compare across them?**
A hand-made mapping table (a dbt seed) turns all 111 labels (pre-2018 "Income/Growth", SEBI's 2017 categories, AMFI's 2025 labels) into one canonical category, asset class and vehicle (active, index, ETF, FoF). It's version-controlled and reviewable, and any new label AMFI introduces is logged as unmapped instead of silently becoming null.

**Q: How do you get historical expense ratios?**
AMFI only shows the current TER. An open-source tracker copies that page into git every hour, so its commit history is a TER time series from April 2023. I clone it (10 MB), take the last version of each month with `git show`, and handle both file layouts. One catch: SEBI's 2026 rules changed what "Total TER" includes, and average direct-plan TER jumps from 0.46 % to 0.62 % that month, so comparisons must stay within one layout.

## P4 — dbt warehouse

**Q: Walk me through your data model.**
A star schema in DuckDB built by dbt. The main fact is `fact_nav_daily`, one row per scheme per NAV date — 37.5 million rows from 2006 to today — with the previous NAV date and the day-on-day change attached. Around it: `dim_scheme` (38,430 share classes with last-known name, AMC, category, plan, option and status), `dim_amc`, `dim_category` and `dim_date`. `fact_ter_monthly` holds expense ratios per fund per month. Below the marts is a staging layer that only types and cleans each source; above them, P5 onwards adds matching and findings.

**Q: How do you know the warehouse is right?**
67 data tests run on every build. Keys are unique and not null, every fact row joins to its dimensions, categorical columns only hold allowed values, and every AMFI label must be in my mapping seed. Cross-table tests reconcile row counts — no valid NAV is lost between the source and the fact table — and check that each full year has 225–260 trading days. An audit table prints the row count at every layer after each run, so a drop is visible immediately. The same dbt project also runs in CI on a few hundred fixture rows, so a broken model fails the push.

**Q: Your data has no holiday calendar. How do you know which days the market was open?**
I read it from the data. Liquid funds publish a NAV every calendar day, weekends included, but equity funds only publish when the market traded. So a day counts as a trading day when at least half the month's peak number of equity funds published. It gives 241 to 250 days in every full year. The one non-market day it includes is 31 March 2024, a Sunday, when funds struck a year-end NAV. For return calculations that's the calendar I actually want.

**Q: What did you do with dirty data?**
I flag it, I don't delete it. Staging keeps the original text next to every cleaned value — AMFI's reports contain about 2,900 NAVs like "N.A." or "#DIV/0!" and a few hundred broken ISINs such as a missing leading "I", which I repair. Checking the ISIN's shape down to the check-digit position caught three typos with the letter O instead of zero, which a simple length check had missed in P2. Big NAV jumps — 2,675 of 37.5 million rows, mostly IDCW payouts and mergers — are flagged and listed for review rather than removed, and the build fails only if they exceed 0.1 % of rows, which would mean a broken release.

**Q: Why dbt rather than a Python script?**
Each model is a plain `select` with its dependencies declared through `ref()`, so dbt knows the order, can rebuild just one model and what's downstream of it, and draws the lineage graph for the docs. Tests sit next to the models in YAML and run in the same command. It's also what analytics-engineering teams use, so the project reads the way their own repos do. Python stays where it's stronger — downloads and regex parsing, which are easier to unit-test in pytest.
