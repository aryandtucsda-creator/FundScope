"""Ingest AMFI's raw daily NAV reports: the only free source of *historical* scheme metadata.

Source: the `data/` folder of github.com/captn3m0/historical-mf-data (MIT), which keeps
AMFI's daily `DownloadNAVHistoryReport` exports unchanged, one file per day:
`data/YYYY/MM/DD.csv`. The SQLite release (P2) is built from these files but drops
everything that is not a NAV row. The files themselves also carry, as bare lines
between the rows:

    Open Ended Schemes ( Equity Scheme - Large Cap Fund )     <- structure + category
    HDFC Mutual Fund                                          <- fund house (AMC)
    119018;HDFC Large Cap Fund - Growth Option - Direct Plan;...

so every row can be tagged with the AMC and the category it was listed under *on that
day*. Newer files also have explicit `Plan` and `Option` columns.

We don't need all ~7,500 days (4.6 GB). Categories change rarely, so we take:
  * the last available file of every month ("month-end snapshots"), and
  * gap-fill days: for any scheme with NAVs that is still in no snapshot (short-lived
    schemes, and closed-ended plans that don't report every day), the file for its last
    NAV date, then its first.
Together these put every scheme with a NAV into at least one snapshot (~400 files).

Output: one Parquet file per snapshot date in data/raw/amfi_daily/snapshots/,
values kept as raw text. A manifest records each file's git blob SHA, so a file AMFI
later corrects (they do backfill) is fetched again; unchanged ones are skipped.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests

from fundscope.config import NAV_ARCHIVE_DATA_URL, NAV_ARCHIVE_TREE_URL, Settings

log = logging.getLogger(__name__)

MANIFEST_FILE = "manifest.json"
WORKERS = 8
TIMEOUT = (15, 120)
HEADERS = {"User-Agent": "FundScope (github.com/aryandtucsda-creator/FundScope)"}

_PATH_RE = re.compile(r"^data/(\d{4})/(\d{2})/(\d{2})\.csv$")
# 'Open Ended Schemes ( Equity Scheme - Large Cap Fund )', 'Close Ended Schemes(Income)',
# 'Interval Fund Schemes ( Income )'
_SECTION_RE = re.compile(r"^\s*(Open|Close|Interval)\b[^()]*\(\s*(.*?)\s*\)\s*$", re.IGNORECASE)

# Column names as AMFI writes them -> our names. Files differ by era; missing ones are null.
COLUMNS = {
    "Scheme Code": "scheme_code",
    "Scheme Name": "scheme_name",
    "Plan": "plan",
    "Option": "option",
    "ISIN Div Payout/ISIN Growth": "isin_growth_payout",
    "ISIN Div Reinvestment": "isin_reinvest",
    "Net Asset Value": "nav",
    "Date": "nav_date",
}

SCHEMA = pa.schema(
    [
        ("snapshot_date", pa.date32()),
        ("scheme_code", pa.int64()),
        ("scheme_name", pa.string()),
        ("plan", pa.string()),
        ("option", pa.string()),
        ("isin_growth_payout", pa.string()),
        ("isin_reinvest", pa.string()),
        ("nav", pa.string()),
        ("nav_date", pa.string()),
        ("amc", pa.string()),
        ("structure", pa.string()),
        ("section", pa.string()),
        ("line_no", pa.int32()),
    ]
)


@dataclass(frozen=True)
class DailyFile:
    day: date
    path: str  # repo path, e.g. data/2026/12/15.csv
    sha: str  # git blob SHA: changes whenever the file's content changes
    size: int


def snapshot_dir(settings: Settings) -> Path:
    return settings.raw_dir / "amfi_daily"


# ---------------------------------------------------------------- listing + choosing days


def list_daily_files(session: requests.Session) -> dict[date, DailyFile]:
    """One API call lists every file in the repo (the recursive git tree)."""
    resp = session.get(NAV_ARCHIVE_TREE_URL, timeout=TIMEOUT)
    resp.raise_for_status()
    tree = resp.json()
    if tree.get("truncated"):
        raise RuntimeError("GitHub returned a truncated tree; listing is incomplete")
    files = {}
    for item in tree["tree"]:
        m = _PATH_RE.match(item["path"])
        if item["type"] == "blob" and m:
            day = date(int(m[1]), int(m[2]), int(m[3]))
            files[day] = DailyFile(day, item["path"], item["sha"], item.get("size", 0))
    return dict(sorted(files.items()))


def month_ends(days: Iterable[date]) -> list[date]:
    """Last available day of each calendar month."""
    last: dict[tuple[int, int], date] = {}
    for d in sorted(days):
        last[(d.year, d.month)] = d
    return sorted(last.values())


def missing_days(nav_parquet: Path, snapshots: Path, available: Iterable[date],
                 which: str = "last") -> list[date]:  # fmt: skip
    """Days to fetch for schemes that have NAVs but appear in no snapshot yet.

    Closed-ended plans (FMPs) don't report every day, so a month-end file can fall inside
    a scheme's life and still not list it. The day of its last NAV (or, failing that, its
    first) is a day it was certainly listed.
    """
    import duckdb

    agg = "max" if which == "last" else "min"
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    con.execute("CREATE TABLE avail (d DATE)")
    con.executemany("INSERT INTO avail VALUES (?)", [(d,) for d in available])
    seen = (
        f"SELECT DISTINCT scheme_code FROM read_parquet('{(snapshots / '*.parquet').as_posix()}')"
        if any(snapshots.glob("*.parquet"))
        else "SELECT NULL::BIGINT AS scheme_code WHERE false"
    )
    rows = con.execute(f"""
        SELECT DISTINCT {agg}(n.date)::DATE AS day
        FROM read_parquet('{nav_parquet.as_posix()}') n
        WHERE n.scheme_code NOT IN ({seen})
        GROUP BY n.scheme_code
    """).fetchall()
    con.close()
    avail = set(available)
    return sorted(r[0] for r in rows if r[0] in avail)


# ---------------------------------------------------------------- parsing one file


def decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def parse_daily(text: str, day: date) -> pa.Table:
    """Turn one AMFI daily report into rows tagged with their AMC and section.

    Values stay as text exactly as AMFI wrote them (stripped of spaces only);
    cleaning belongs to staging.
    """
    lines = text.splitlines()
    header = [h.strip() for h in lines[0].split(";")]
    if "Scheme Code" not in header or "Net Asset Value" not in header:
        raise ValueError(f"{day}: unexpected header {header!r}")
    idx = {COLUMNS[h]: i for i, h in enumerate(header) if h in COLUMNS}

    cols: dict[str, list] = {f.name: [] for f in SCHEMA}
    amc = structure = section = None
    for line_no, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        if ";" not in line:
            m = _SECTION_RE.match(line)
            if m:
                structure, section, amc = m[1].capitalize(), m[2], None
            else:
                amc = line.strip()
            continue
        parts = [p.strip() for p in line.split(";")]
        try:
            code = int(parts[idx["scheme_code"]])
        except (ValueError, IndexError):
            log.debug("%s line %d: no scheme code: %r", day, line_no, line[:80])
            continue
        for name in ("scheme_name", "plan", "option", "isin_growth_payout", "isin_reinvest",
                     "nav", "nav_date"):  # fmt: skip
            i = idx.get(name)
            value = parts[i] if i is not None and i < len(parts) else None
            cols[name].append(value or None)
        cols["snapshot_date"].append(day)
        cols["scheme_code"].append(code)
        cols["amc"].append(amc)
        cols["structure"].append(structure)
        cols["section"].append(section)
        cols["line_no"].append(line_no)
    return pa.table(cols, schema=SCHEMA)


# ---------------------------------------------------------------- fetch + store


def _fetch_one(session: requests.Session, f: DailyFile, out_dir: Path) -> tuple[DailyFile, int]:
    for attempt in range(1, 4):
        try:
            resp = session.get(f"{NAV_ARCHIVE_DATA_URL}/{f.path}", timeout=TIMEOUT)
            resp.raise_for_status()
            break
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(5 * attempt)
    table = parse_daily(decode(resp.content), f.day)
    final = out_dir / f"{f.day.isoformat()}.parquet"
    part = final.with_name(final.name + ".part")
    pq.write_table(table, part, compression="zstd")
    part.replace(final)
    return f, table.num_rows


def _fetch_all(session, files: list[DailyFile], out_dir: Path, have: dict, manifest_path: Path):
    started, done_bytes = time.monotonic(), 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(_fetch_one, session, f, out_dir) for f in files]
        for n, fut in enumerate(as_completed(futures), start=1):
            f, rows = fut.result()
            have[f.day.isoformat()] = {"sha": f.sha, "rows": rows}
            done_bytes += f.size
            if n % 50 == 0 or n == len(files):
                log.info("  fetched %d/%d files (%.0f MB)", n, len(files), done_bytes / 1e6)
                # save progress, so an interrupted run resumes where it stopped
                _write_manifest(manifest_path, have)
    if files:
        log.info("  done in %.0fs", time.monotonic() - started)


def run(settings: Settings, *, force: bool = False) -> dict:
    base = snapshot_dir(settings)
    out_dir = base / "snapshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = base / MANIFEST_FILE
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    have: dict[str, dict] = manifest.get("files", {})
    nav_parquet = settings.raw_dir / "nav_archive" / "nav.parquet"

    def stale(d: date) -> bool:
        return (
            force
            or have.get(d.isoformat(), {}).get("sha") != available[d].sha
            or not (out_dir / f"{d.isoformat()}.parquet").exists()
        )

    with requests.Session() as session:
        session.headers.update(HEADERS)
        available = list_daily_files(session)
        log.info("archive lists %s daily files (%s -> %s)", f"{len(available):,}",
                 min(available), max(available))  # fmt: skip

        # 1. month-ends; 2-3. days for schemes still missing (their last, then first NAV day)
        # Days fetched by earlier runs are re-checked too, so AMFI's corrections arrive.
        rounds = [("month-end", lambda: month_ends(available))]
        if nav_parquet.exists():
            for which in ("last", "first"):

                def choose(w=which):
                    return missing_days(nav_parquet, out_dir, available, w)

                rounds.append((f"gap-fill ({which} NAV day)", choose))
        else:
            log.warning("no nav.parquet yet (run the NAV ingest first); month-ends only")

        kept = {d for d in map(date.fromisoformat, have) if d in available}
        for label, choose in rounds:
            days = sorted(set(choose()) | (kept if label == "month-end" else set()))
            todo = [available[d] for d in days if stale(d)]
            log.info("%s: %d days, %d to fetch", label, len(days), len(todo))
            _fetch_all(session, todo, out_dir, have, manifest_path)

    return _write_manifest(manifest_path, have)


def _write_manifest(path: Path, files: dict) -> dict:
    manifest = {
        "source": "github.com/captn3m0/historical-mf-data (data/ folder)",
        "snapshots": len(files),
        "rows": sum(v["rows"] for v in files.values()),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": dict(sorted(files.items())),
    }
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(manifest, indent=1))
    part.replace(path)
    return manifest


__all__ = ["DailyFile", "decode", "list_daily_files", "missing_days", "month_ends",
           "parse_daily", "run"]  # fmt: skip
