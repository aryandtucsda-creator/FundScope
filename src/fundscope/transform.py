"""Run the dbt project in transform/ against the DuckDB warehouse (built in P4)."""

from __future__ import annotations

import logging

from fundscope.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.info("build is not built yet (comes in P4). Warehouse: %s", settings.warehouse_path)
