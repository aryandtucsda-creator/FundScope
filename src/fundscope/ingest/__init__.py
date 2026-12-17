"""Download raw data into data/raw.

P2 adds nav_archive.py (historical-mf-data SQLite -> Parquet).
P3 adds amfi_master.py and ter.py; P9 adds flows.py.
"""

from __future__ import annotations

import logging

from fundscope.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.info("ingest is not built yet (comes in P2). Raw folder: %s", settings.raw_dir)
