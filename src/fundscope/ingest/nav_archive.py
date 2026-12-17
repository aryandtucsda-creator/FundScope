"""Ingest the historical-mf-data archive: every NAV of every Indian mutual fund scheme.

Source: github.com/captn3m0/historical-mf-data (MIT). A new release is published daily
as a zstd-compressed SQLite file with three tables:

    schemes    (scheme_code INTEGER, scheme_name TEXT)
    securities (isin TEXT UNIQUE, type INTEGER, scheme_code INTEGER)
    nav        (scheme_code INTEGER, date, nav FLOAT)

Steps:  resolve latest release -> download .zst -> decompress to .db
        -> write one Parquet file per table -> profile -> remove the .db

Raw means faithful: values are not cleaned here (that is dbt staging's job, P4).
The only change is that `nav` is split into a numeric column and a `nav_raw` text
column, because SQLite lets a FLOAT column hold strings such as '#N/A' and Parquet
needs one type per column.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests
import zstandard

from fundscope.config import NAV_ARCHIVE_URL, Settings

log = logging.getLogger(__name__)

ARCHIVE_FILE = "funds.db.zst"
DB_FILE = "funds.db"
MANIFEST_FILE = "manifest.json"
PROFILE_FILE = "profile.json"
BATCH_ROWS = 500_000
PROGRESS_ROWS = 5_000_000  # log a line every 5 M rows on big tables
CHUNK_BYTES = 1 << 20  # 1 MiB
TIMEOUT = (15, 120)  # connect, read seconds
HEADERS = {"User-Agent": "FundScope (github.com/aryandtucsda-creator/FundScope)"}

# Each table is read with a query, so the Parquet schema is explicit and stable.
TABLES: dict[str, tuple[str, pa.Schema]] = {
    "schemes": (
        "SELECT scheme_code, scheme_name FROM schemes",
        pa.schema([("scheme_code", pa.int64()), ("scheme_name", pa.string())]),
    ),
    "securities": (
        "SELECT isin, type, scheme_code FROM securities",
        pa.schema([("isin", pa.string()), ("type", pa.int64()), ("scheme_code", pa.int64())]),
    ),
    "nav": (
        """
        SELECT scheme_code,
               CAST(date AS TEXT) AS date,
               CASE WHEN typeof(nav) IN ('real', 'integer') THEN nav END AS nav,
               CASE WHEN typeof(nav) IN ('text', 'blob') THEN CAST(nav AS TEXT) END AS nav_raw
        FROM nav
        """,
        pa.schema(
            [
                ("scheme_code", pa.int64()),
                ("date", pa.string()),
                ("nav", pa.float64()),
                ("nav_raw", pa.string()),
            ]
        ),
    ),
}

_TAG_RE = re.compile(r"/releases/download/([^/]+)/")


@dataclass
class Release:
    tag: str
    url: str


def archive_dir(settings: Settings) -> Path:
    return settings.raw_dir / "nav_archive"


# ---------------------------------------------------------------- release + download


def tag_from_url(url: str) -> str | None:
    """'.../releases/download/v2026.12.17/funds.db.zst' -> 'v2026.12.17'."""
    match = _TAG_RE.search(url)
    return match.group(1) if match else None


def resolve_latest(session: requests.Session, url: str = NAV_ARCHIVE_URL) -> Release:
    """Follow GitHub's 'latest' redirect once to learn today's release tag."""
    resp = session.head(url, allow_redirects=False, timeout=TIMEOUT)
    location = resp.headers.get("Location", "")
    tag = tag_from_url(location)
    if resp.status_code in (301, 302, 303, 307, 308) and tag:
        return Release(tag=tag, url=location)
    log.warning("could not read release tag (HTTP %s); downloading 'latest'", resp.status_code)
    return Release(tag="unknown", url=url)


def download(session: requests.Session, url: str, dest: Path) -> int:
    """Stream to a .part file and rename at the end, so a broken download never looks done."""
    part = dest.with_name(dest.name + ".part")
    started = time.monotonic()
    with session.get(url, stream=True, timeout=TIMEOUT) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length", 0))
        done, next_report = 0, 0.0
        with part.open("wb") as fh:
            for chunk in resp.iter_content(CHUNK_BYTES):
                fh.write(chunk)
                done += len(chunk)
                if total and done / total >= next_report:
                    log.info(
                        "  downloaded %3.0f%%  (%s of %s)",
                        100 * done / total,
                        _mb(done),
                        _mb(total),
                    )
                    next_report += 0.1
    if total and done != total:
        raise OSError(f"download incomplete: got {done} of {total} bytes")
    part.replace(dest)
    log.info("downloaded %s in %.0fs", _mb(done), time.monotonic() - started)
    return done


def decompress(src: Path, dest: Path) -> int:
    """Stream-decompress a .zst file (constant memory, however large the file)."""
    part = dest.with_name(dest.name + ".part")
    with src.open("rb") as fin, part.open("wb") as fout:
        reader = zstandard.ZstdDecompressor().stream_reader(fin)
        shutil.copyfileobj(reader, fout, CHUNK_BYTES)
    part.replace(dest)
    size = dest.stat().st_size
    log.info("decompressed to %s", _mb(size))
    return size


# ---------------------------------------------------------------- SQLite -> Parquet


def _batches(conn: sqlite3.Connection, query: str, schema: pa.Schema) -> Iterator[pa.RecordBatch]:
    cur = conn.execute(query)
    while rows := cur.fetchmany(BATCH_ROWS):
        columns = list(zip(*rows, strict=True))
        yield pa.RecordBatch.from_arrays(
            [pa.array(col, type=field.type) for col, field in zip(columns, schema, strict=True)],
            schema=schema,
        )


def sqlite_to_parquet(db_path: Path, out_dir: Path) -> dict[str, int]:
    """Write each table to <out_dir>/<table>.parquet; returns rows written per table."""
    counts: dict[str, int] = {}
    uri = f"file:{db_path.as_posix()}?mode=ro"
    # closing() matters: `with sqlite3.connect()` alone only commits, it does not close,
    # and Windows refuses to delete a file that is still open.
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        for table, (query, schema) in TABLES.items():
            started = time.monotonic()
            final = out_dir / f"{table}.parquet"
            part = out_dir / f"{table}.parquet.part"
            rows = 0
            with pq.ParquetWriter(part, schema, compression="zstd") as writer:
                for batch in _batches(conn, query, schema):
                    writer.write_batch(batch)
                    rows += batch.num_rows
                    if rows % PROGRESS_ROWS < batch.num_rows:
                        log.info("  %-10s %12s rows so far...", table, f"{rows:,}")
            part.replace(final)
            counts[table] = rows
            log.info(
                "  %-10s %12s rows  %8s  %.0fs",
                table,
                f"{rows:,}",
                _mb(final.stat().st_size),
                time.monotonic() - started,
            )
    return counts


# ---------------------------------------------------------------- profile


def profile(out_dir: Path) -> dict:
    """Headline facts about the raw data, computed with DuckDB straight from Parquet."""
    import duckdb

    def p(table: str) -> str:
        return f"read_parquet('{(out_dir / f'{table}.parquet').as_posix()}')"

    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    q = lambda sql: con.execute(sql).fetchall()  # noqa: E731

    nav_rows, nav_schemes, numeric, raw_text, nulls, min_d, max_d = q(f"""
        SELECT count(*), count(DISTINCT scheme_code),
               count(nav), count(nav_raw), count(*) - count(nav) - count(nav_raw),
               min(date), max(date)
        FROM {p("nav")}
    """)[0]
    dupes = q(f"""SELECT count(*) FROM (SELECT scheme_code, date FROM {p("nav")}
                  GROUP BY ALL HAVING count(*) > 1)""")[0][0]
    date_shapes = q(f"""SELECT regexp_replace(date, '[0-9]', '9', 'g') AS shape, count(*)
                        FROM {p("nav")} GROUP BY 1 ORDER BY 2 DESC LIMIT 5""")
    bad_nav = q(f"""SELECT nav_raw, count(*) FROM {p("nav")} WHERE nav_raw IS NOT NULL
                    GROUP BY 1 ORDER BY 2 DESC LIMIT 10""")
    non_positive = q(f"SELECT count(*) FROM {p('nav')} WHERE nav <= 0")[0][0]
    per_year = q(f"""SELECT substr(date, 1, 4) AS year, count(*), count(DISTINCT scheme_code)
                     FROM {p("nav")} GROUP BY 1 ORDER BY 1""")

    schemes = q(f"SELECT count(*), count(DISTINCT scheme_code) FROM {p('schemes')}")[0]
    no_nav = q(f"""SELECT count(*) FROM {p("schemes")} s
                   WHERE NOT EXISTS (SELECT 1 FROM {p("nav")} n
                                     WHERE n.scheme_code = s.scheme_code)""")[0][0]
    orphan_nav = q(f"""SELECT count(DISTINCT scheme_code) FROM {p("nav")} n
                       WHERE NOT EXISTS (SELECT 1 FROM {p("schemes")} s
                                         WHERE s.scheme_code = n.scheme_code)""")[0][0]
    sec_rows, sec_isins = q(f"SELECT count(*), count(DISTINCT isin) FROM {p('securities')}")[0]
    sec_types = q(f"SELECT type, count(*) FROM {p('securities')} GROUP BY 1 ORDER BY 1")
    bad_isins = q(f"""SELECT count(*) FROM {p("securities")}
                      WHERE NOT regexp_full_match(isin, 'IN[A-Z0-9]{{10}}')""")[0][0]
    con.close()

    return {
        "nav": {
            "rows": nav_rows,
            "schemes": nav_schemes,
            "first_date": min_d,
            "last_date": max_d,
            "numeric_nav": numeric,
            "text_nav": raw_text,
            "null_nav": nulls,
            "non_positive_nav": non_positive,
            "duplicate_scheme_date_pairs": dupes,
            "date_formats": {shape: n for shape, n in date_shapes},
            "top_text_navs": {value: n for value, n in bad_nav},
            "by_year": {y: {"rows": r, "schemes": s} for y, r, s in per_year},
        },
        "schemes": {
            "rows": schemes[0],
            "distinct_codes": schemes[1],
            "without_any_nav": no_nav,
            "nav_codes_missing_from_schemes": orphan_nav,
        },
        "securities": {
            "rows": sec_rows,
            "distinct_isins": sec_isins,
            "by_type": {str(t): n for t, n in sec_types},
            "isins_not_matching_IN_plus_10": bad_isins,
        },
    }


def _log_profile(prof: dict) -> None:
    nav, sch, sec = prof["nav"], prof["schemes"], prof["securities"]
    log.info("profile")
    log.info("  NAV rows      %s across %s schemes", f"{nav['rows']:,}", f"{nav['schemes']:,}")
    log.info("  date range    %s -> %s", nav["first_date"], nav["last_date"])
    log.info(
        "  NAV values    %s numeric, %s text, %s null, %s <= 0",
        f"{nav['numeric_nav']:,}",
        f"{nav['text_nav']:,}",
        f"{nav['null_nav']:,}",
        f"{nav['non_positive_nav']:,}",
    )
    log.info("  duplicates    %s (scheme, date) pairs", f"{nav['duplicate_scheme_date_pairs']:,}")
    log.info(
        "  schemes       %s (%s with no NAV)", f"{sch['rows']:,}", f"{sch['without_any_nav']:,}"
    )
    log.info(
        "  securities    %s ISINs (%s malformed)",
        f"{sec['distinct_isins']:,}",
        f"{sec['isins_not_matching_IN_plus_10']:,}",
    )


# ---------------------------------------------------------------- orchestration


def remove_file(path: Path, attempts: int = 6, wait: float = 5.0) -> bool:
    """Delete a file, retrying while Windows reports it locked.

    A freshly written 1.2 GB file is often held open for a few seconds by antivirus or
    the search indexer (WinError 32). The Parquet output is already complete by then, so
    if the lock outlasts the retries we warn and carry on instead of failing the run.
    """
    for attempt in range(1, attempts + 1):
        try:
            path.unlink(missing_ok=True)
            return True
        except PermissionError:
            if attempt == attempts:
                log.warning("could not delete %s (still locked); delete it by hand", path)
                return False
            log.info("  %s is locked by another program; retrying in %.0fs", path.name, wait)
            time.sleep(wait)
    return False


def run(settings: Settings, *, force: bool = False, keep_db: bool = False) -> dict:
    out_dir = archive_dir(settings)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / MANIFEST_FILE
    previous = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    with requests.Session() as session:
        session.headers.update(HEADERS)
        release = resolve_latest(session)
        log.info("latest release: %s", release.tag)

        up_to_date = (
            previous.get("tag") == release.tag
            and release.tag != "unknown"
            and all((out_dir / f"{t}.parquet").exists() for t in TABLES)
        )
        if up_to_date and not force:
            log.info("already have %s; nothing to do (use --force to rebuild)", release.tag)
            return previous

        archive = out_dir / ARCHIVE_FILE
        if archive.exists() and previous.get("tag") == release.tag and not force:
            log.info("reusing downloaded %s", ARCHIVE_FILE)
        else:
            download(session, release.url, archive)

    db_path = out_dir / DB_FILE
    decompress(archive, db_path)
    log.info("converting SQLite -> Parquet")
    counts = sqlite_to_parquet(db_path, out_dir)
    if not keep_db:
        remove_file(db_path)

    prof = profile(out_dir)
    (out_dir / PROFILE_FILE).write_text(json.dumps(prof, indent=2))
    _log_profile(prof)

    manifest = {
        "source": "github.com/captn3m0/historical-mf-data",
        "tag": release.tag,
        "url": release.url,
        "archive_bytes": archive.stat().st_size,
        "rows": counts,
        "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2))
    log.info("wrote %s and %s in %s", MANIFEST_FILE, PROFILE_FILE, out_dir)
    return manifest


def _mb(n: int) -> str:
    return f"{n / 1e6:,.1f} MB"


__all__ = [
    "Release",
    "decompress",
    "profile",
    "remove_file",
    "run",
    "sqlite_to_parquet",
    "tag_from_url",
]
