"""Write the JSON/Parquet files the static site reads (built in P10)."""

from __future__ import annotations

import logging

from fundscope.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.info("export is not built yet (comes in P10). Export folder: %s", settings.export_dir)
