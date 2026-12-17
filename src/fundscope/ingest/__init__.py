"""Download raw data into data/raw.

P2: nav_archive.py (historical-mf-data SQLite -> Parquet).
P3 adds amfi_master.py and ter.py; P9 adds flows.py.
"""

from __future__ import annotations

from fundscope.config import Settings
from fundscope.ingest import nav_archive


def run(settings: Settings, *, force: bool = False, keep_db: bool = False) -> None:
    nav_archive.run(settings, force=force, keep_db=keep_db)
