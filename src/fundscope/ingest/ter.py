"""Ingest expense-ratio (TER) history for every scheme, one snapshot per month.

Source: github.com/captn3m0/india-mutual-fund-ter-tracker (MIT), which copies AMFI's
"TER of MF Schemes" page into `data.csv` every hour and commits any change. The git
history *is* the TER history: April 2023 onwards, ~5,000 versions. We clone it (≈10 MB)
and read the last version of each month with `git show`.

Two layouts exist, and both are kept:
  v1 (Apr 2023 – Mar 2026): keyed by scheme name; Base TER + Regulation 52(6A) extras + GST
  v2 (Apr 2026 –):          keyed by NSDL scheme code; SEBI's new breakup —
                            Base Expense Ratio (BER) + brokerage + transaction cost + levies
Rows are per *fund* (one row with a Regular and a Direct column), not per AMFI scheme
code, so matching TER to schemes uses the fund name: that happens in P5 with the
direct/regular twin matching, which needs the same normalised names.

Output: data/raw/ter/ter_monthly.parquet  (+ manifest.json)
Needs `git` on PATH (VS Code's Git, or the GitHub Actions runner).
"""

from __future__ import annotations

import csv
import io
import json
import logging
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from fundscope.config import TER_TRACKER_GIT_URL, Settings

log = logging.getLogger(__name__)

REPO_DIR = "tracker.git"
OUTPUT_FILE = "ter_monthly.parquet"
MANIFEST_FILE = "manifest.json"
DATA_PATH = "data.csv"

SCHEMA = pa.schema(
    [
        ("month", pa.string()),  # YYYY-MM
        ("as_of", pa.timestamp("s", tz="UTC")),  # commit time of the version used
        ("commit", pa.string()),
        ("layout", pa.string()),  # v1 | v2
        ("nsdl_scheme_code", pa.string()),  # v2 only
        ("scheme_name", pa.string()),
        ("regular_base", pa.float64()),  # v1 'Base TER', v2 'BER'
        ("regular_total", pa.float64()),
        ("direct_base", pa.float64()),
        ("direct_total", pa.float64()),
    ]
)


def repo_path(settings: Settings) -> Path:
    return settings.raw_dir / "ter" / REPO_DIR


def _git(*args: str, repo: Path | None = None) -> str:
    cmd = ["git", *(["--git-dir", str(repo)] if repo else []), *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout  # fmt: skip


def sync_repo(repo: Path) -> None:
    """Clone once (bare: history only, no working copy), then fetch new commits."""
    if shutil.which("git") is None:
        raise RuntimeError("git is not installed or not on PATH; it is needed for TER history")
    if (repo / "HEAD").exists():
        _git("fetch", "--quiet", "origin", "+refs/heads/*:refs/heads/*", repo=repo)
    else:
        repo.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--quiet", "--bare", TER_TRACKER_GIT_URL, str(repo))


def monthly_commits(log_text: str) -> dict[str, tuple[str, datetime]]:
    """From `git log --format='%H %cI'` lines, the last commit of each UTC month."""
    best: dict[str, tuple[str, datetime]] = {}
    for line in log_text.splitlines():
        if not line.strip():
            continue
        sha, stamp = line.split()
        when = datetime.fromisoformat(stamp).astimezone(timezone.utc)
        month = when.strftime("%Y-%m")
        if month not in best or when > best[month][1]:
            best[month] = (sha, when)
    return dict(sorted(best.items()))


def _num(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def _find(header: list[str], plan: str, *needles: str) -> str | None:
    for h in header:
        if h.startswith(f"{plan} Plan - ") and any(n in h for n in needles):
            return h
    return None


def parse_ter_csv(text: str) -> tuple[str, list[dict]]:
    """Read one data.csv version; returns (layout, rows) with the columns of SCHEMA."""
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    layout = "v2" if "NSDL Scheme Code" in header else "v1"
    cols = {
        "regular_base": _find(header, "Regular", "Base TER", "Base Expense Ratio"),
        "regular_total": _find(header, "Regular", "Total TER"),
        "direct_base": _find(header, "Direct", "Base TER", "Base Expense Ratio"),
        "direct_total": _find(header, "Direct", "Total TER"),
    }
    if not cols["regular_total"] or not cols["direct_total"]:
        raise ValueError(f"TER file without Total TER columns: {header!r}")
    rows = []
    for rec in reader:
        rows.append(
            {
                "layout": layout,
                "nsdl_scheme_code": (rec.get("NSDL Scheme Code") or "").strip() or None,
                "scheme_name": (rec.get("Scheme Name") or "").strip() or None,
                **{k: _num(rec.get(h)) if h else None for k, h in cols.items()},
            }
        )
    return layout, rows


def run(settings: Settings, *, force: bool = False) -> dict:
    out_dir = settings.raw_dir / "ter"
    out_dir.mkdir(parents=True, exist_ok=True)
    repo = repo_path(settings)
    manifest_path = out_dir / MANIFEST_FILE
    previous = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    sync_repo(repo)
    months = monthly_commits(_git("log", "--format=%H %cI", "main", "--", DATA_PATH, repo=repo))
    chosen = {m: sha for m, (sha, _) in months.items()}
    if not force and previous.get("commits") == chosen and (out_dir / OUTPUT_FILE).exists():
        log.info("TER history unchanged (%d months); nothing to do", len(chosen))
        return previous

    rows, layouts = [], {}
    for month, (sha, when) in months.items():
        layout, recs = parse_ter_csv(_git("show", f"{sha}:{DATA_PATH}", repo=repo))
        layouts[month] = layout
        for rec in recs:
            rows.append({"month": month, "as_of": when, "commit": sha, **rec})

    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    part = out_dir / f"{OUTPUT_FILE}.part"
    pq.write_table(table, part, compression="zstd")
    part.replace(out_dir / OUTPUT_FILE)

    manifest = {
        "source": "github.com/captn3m0/india-mutual-fund-ter-tracker",
        "months": len(months),
        "first_month": min(months),
        "last_month": max(months),
        "rows": table.num_rows,
        "layouts": {v: sum(1 for x in layouts.values() if x == v) for v in ("v1", "v2")},
        "layout_change": next((m for m, v in layouts.items() if v == "v2"), None),
        "missing_total_ter": {
            "regular": sum(r["regular_total"] is None for r in rows),
            "direct": sum(r["direct_total"] is None for r in rows),
        },
        "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commits": chosen,
    }
    manifest_path.write_text(json.dumps(manifest, indent=1))
    log.info("TER: %d monthly snapshots (%s -> %s), %s rows; layout v2 from %s",
             len(months), manifest["first_month"], manifest["last_month"],
             f"{table.num_rows:,}", manifest["layout_change"])  # fmt: skip
    return manifest


__all__ = ["monthly_commits", "parse_ter_csv", "run", "sync_repo"]
