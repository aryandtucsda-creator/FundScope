"""Download raw data into data/raw, then derive scheme metadata into data/interim.

Steps, in order (each can be run alone with `fundscope ingest --only STEP`):
  nav    nav_archive.py   historical-mf-data SQLite release -> NAV Parquet          (P2)
  amfi   amfi_daily.py    AMFI's raw daily reports -> AMC/category/plan snapshots   (P3)
  ter    ter.py           TER tracker git history -> monthly expense ratios         (P3)
  meta   metadata/build   one row per scheme: AMC, category, plan, option           (P3)
P9 adds flows.py.
"""

from __future__ import annotations

import logging

from fundscope.config import Settings
from fundscope.ingest import amfi_daily, nav_archive, ter

log = logging.getLogger(__name__)

STEPS = ("nav", "amfi", "ter", "meta")


def run(
    settings: Settings,
    *,
    force: bool = False,
    keep_db: bool = False,
    only: str | None = None,
) -> None:
    from fundscope.metadata.build import build  # imported here: metadata imports ingest

    steps = [only] if only else list(STEPS)
    for step in steps:
        log.info("-- %s --", step)
        if step == "nav":
            nav_archive.run(settings, force=force, keep_db=keep_db)
        elif step == "amfi":
            amfi_daily.run(settings, force=force)
        elif step == "ter":
            ter.run(settings, force=force)
        elif step == "meta":
            build(settings)
        else:
            raise ValueError(f"unknown ingest step {step!r}; choose from {STEPS}")
