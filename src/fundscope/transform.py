"""Build the DuckDB warehouse by running the dbt project in transform/ (P4).

`fundscope build` = check the inputs exist -> point dbt at them -> `dbt build` (seeds,
models and data tests in dependency order) -> print row counts from audit_row_counts
and the P5 match rates and P6 return coverage from audit_match_rates, then the P7
headline findings from findings.mart_headlines.
dbt runs in this Python process through its programmatic API (dbtRunner), so the
command works the same on Windows, in CI and in the nightly job.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from fundscope.config import DATA_DIR_ENV, Settings

log = logging.getLogger(__name__)

WAREHOUSE_ENV = "FUNDSCOPE_WAREHOUSE"

# Files `fundscope ingest` must have produced, relative to the data folder.
REQUIRED_INPUTS: tuple[str, ...] = (
    "raw/nav_archive/nav.parquet",
    "raw/nav_archive/schemes.parquet",
    "raw/nav_archive/securities.parquet",
    "raw/amfi_daily/snapshots",
    "raw/ter/ter_monthly.parquet",
    "interim/scheme_meta.parquet",
)


class BuildError(RuntimeError):
    """The warehouse could not be built; the message says what to do."""


def missing_inputs(settings: Settings) -> list[str]:
    missing = []
    for rel in REQUIRED_INPUTS:
        path = settings.data_dir / rel
        if not path.exists() or (path.is_dir() and not any(path.glob("*.parquet"))):
            missing.append(rel)
    return missing


def dbt_env(settings: Settings) -> dict[str, str]:
    """Environment variables the dbt project reads (see transform/profiles.yml).

    Forward slashes, because the paths end up inside SQL strings (read_parquet('C:/...')).
    """
    return {
        DATA_DIR_ENV: settings.data_dir.as_posix(),
        WAREHOUSE_ENV: settings.warehouse_path.as_posix(),
    }


def dbt_args(
    settings: Settings,
    command: Sequence[str] = ("build",),
    *,
    select: str | None = None,
    target_path: Path | None = None,
    dbt_vars: Mapping[str, Any] | None = None,
) -> list[str]:
    project = str(settings.transform_dir)
    args = [*command, "--project-dir", project, "--profiles-dir", project]
    if select:
        args += ["--select", select]
    if target_path is not None:
        args += ["--target-path", str(target_path), "--log-path", str(target_path / "logs")]
    if dbt_vars:
        args += ["--vars", json.dumps(dict(dbt_vars))]
    return args


@contextlib.contextmanager
def _env(values: Mapping[str, str]) -> Iterator[None]:
    old = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _invoke(args: list[str]) -> None:
    try:
        from dbt.cli.main import dbtRunner
    except ImportError as exc:  # dbt is an optional extra
        raise BuildError('dbt is not installed. Run: pip install -e ".[dev,dbt]"') from exc

    log.debug("dbt %s", " ".join(args))
    try:
        result = dbtRunner().invoke(args)
    finally:
        _release_warehouse()
    if result.exception is not None:
        text = str(result.exception)
        hint = ""
        if "lock" in text.lower():
            hint = (
                " The warehouse file is open in another program (a notebook, DBeaver, "
                "another terminal); close it and run again."
            )
        raise BuildError(f"dbt stopped with an error: {text}.{hint}") from result.exception
    if not result.success:
        raise BuildError(
            "dbt build failed: scroll up to the lines marked FAIL or ERROR. "
            "Compiled SQL for each failing test is in transform/target/compiled/."
        )


def _release_warehouse() -> None:
    """Close the DuckDB connection that dbt-duckdb keeps open after a run.

    dbt-duckdb caches one connection per process (normally closed at exit). While it is
    open, this process cannot reopen the file read-only to print row counts, and a
    second build in the same process (tests) would reuse a stale handle. This touches a
    private attribute, so any failure is ignored: the worst case is the old behaviour.
    """
    try:
        from dbt.adapters.duckdb.connections import DuckDBConnectionManager as manager

        with manager._LOCK:
            if manager._ENV is not None:
                manager._ENV.close()
            manager._ENV = None
    except Exception as exc:  # pragma: no cover - depends on dbt-duckdb internals
        log.debug("could not release dbt-duckdb connection: %s", exc)


def row_counts(warehouse: Path) -> list[tuple[str, str, int, int]]:
    import duckdb

    with duckdb.connect(str(warehouse), read_only=True) as con:
        return con.sql(
            "select layer, model, n_rows, n_schemes from audit.audit_row_counts order by all"
        ).fetchall()


def _log_counts(warehouse: Path) -> None:
    try:
        rows = row_counts(warehouse)
    except Exception as exc:  # counts are a report, not part of the build
        log.warning("could not read audit.audit_row_counts: %s", exc)
        return
    log.info("Row counts (audit.audit_row_counts):")
    log.info("  %-10s %-29s %14s %10s", "layer", "model", "rows", "schemes")
    for layer, model, n_rows, n_schemes in rows:
        schemes = f"{n_schemes:,}" if n_schemes else "-"
        log.info("  %-10s %-29s %14s %10s", layer, model, f"{n_rows:,}", schemes)


def match_rates(warehouse: Path) -> list[tuple[str, str, int, int]]:
    import duckdb

    with duckdb.connect(str(warehouse), read_only=True) as con:
        return con.sql(
            "select area, measure, matched, eligible from audit.audit_match_rates "
            "order by list_position(['twins', 'ter', 'benchmark', 'category', 'returns'], area), "
            "measure"
        ).fetchall()


def _log_match_rates(warehouse: Path) -> None:
    try:
        rows = match_rates(warehouse)
    except Exception as exc:  # a report, not part of the build
        log.warning("could not read audit.audit_match_rates: %s", exc)
        return
    log.info("Match rates (audit.audit_match_rates):")
    for area, measure, matched, eligible in rows:
        pct = 100 * matched / eligible if eligible else None
        if pct is None:
            share = "    -  "
        elif 0 < pct < 0.1:
            share = f"{pct:5.3f} %"  # the screening touches ~0.002 % of NAV steps
        else:
            share = f"{pct:5.1f} %"
        log.info("  %-10s %s  %s of %s  %s", area, share, f"{matched:,}", f"{eligible:,}", measure)


def headlines(warehouse: Path) -> list[tuple[str, str, str, float, str, str]]:
    import duckdb

    with duckdb.connect(str(warehouse), read_only=True) as con:
        return con.sql(
            "select finding, key, label, value, unit, detail from findings.mart_headlines "
            "order by position"
        ).fetchall()


def format_value(value: float, unit: str) -> str:
    """A headline value as a reader would write it: 41.5 %, Rs 1.64 lakh, 1.15 % a year."""
    if unit == "share":
        return f"{100 * value:.1f} %"
    if unit == "rupees":
        return f"Rs {value / 1e5:.2f} lakh" if abs(value) >= 1e5 else f"Rs {value:,.0f}"
    if unit == "rate":
        return f"{100 * value:+.2f} % a year"
    if unit == "points":
        return f"{value:.3f} points"
    return f"{value:g}"


def _log_headlines(warehouse: Path) -> None:
    try:
        rows = headlines(warehouse)
    except Exception as exc:  # a report, not part of the build
        log.warning("could not read findings.mart_headlines: %s", exc)
        return
    log.info("Headline findings (findings.mart_headlines):")
    for finding, _key, label, value, unit, detail in rows:
        log.info("  %-4s %-17s %s", finding, format_value(value, unit), label)
        log.info("       %-17s %s", "", detail)


def run(
    settings: Settings,
    *,
    select: str | None = None,
    docs: bool = False,
    target_path: Path | None = None,
    dbt_vars: Mapping[str, Any] | None = None,
) -> None:
    """Run `dbt build` (optionally only `select`), then `dbt docs generate` if docs."""
    missing = missing_inputs(settings)
    if missing:
        raise BuildError(
            "Missing inputs in "
            + str(settings.data_dir)
            + ": "
            + ", ".join(missing)
            + ". Run `fundscope ingest` first."
        )
    settings.warehouse_dir.mkdir(parents=True, exist_ok=True)
    log.info("warehouse: %s", settings.warehouse_path)

    with _env(dbt_env(settings)):
        _invoke(dbt_args(settings, select=select, target_path=target_path, dbt_vars=dbt_vars))
        if docs:
            _invoke(
                dbt_args(settings, ("docs", "generate"), target_path=target_path, dbt_vars=dbt_vars)
            )
            log.info(
                "docs written; view them with: "
                "dbt docs serve --project-dir transform --profiles-dir transform"
            )

    if not select:
        _log_counts(settings.warehouse_path)
        _log_match_rates(settings.warehouse_path)
        _log_headlines(settings.warehouse_path)
