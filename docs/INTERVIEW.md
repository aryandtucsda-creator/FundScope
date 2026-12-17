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
