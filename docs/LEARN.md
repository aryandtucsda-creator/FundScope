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
