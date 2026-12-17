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
