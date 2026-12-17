"""Paths and settings in one place.

Every other module asks this file where things live, so moving the data folder
is a one-line change: set the FUNDSCOPE_DATA_DIR environment variable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# src/fundscope/config.py -> parents[2] is the repository root
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR_ENV = "FUNDSCOPE_DATA_DIR"

# Data sources. Exact formats are verified in the part that first uses them.
NAV_ARCHIVE_URL = (
    "https://github.com/captn3m0/historical-mf-data/releases/latest/download/funds.db.zst"  # P2
)
AMFI_NAV_ALL_URL = "https://www.amfiindia.com/spages/NAVAll.txt"  # P3
MFAPI_BASE_URL = "https://api.mfapi.in/mf"  # fallback / daily top-up


@dataclass(frozen=True)
class Settings:
    """Resolved locations for one run of the pipeline."""

    project_root: Path
    data_dir: Path

    @property
    def raw_dir(self) -> Path:
        """Downloaded files, stored as Parquet (git-ignored)."""
        return self.data_dir / "raw"

    @property
    def warehouse_dir(self) -> Path:
        return self.data_dir / "warehouse"

    @property
    def warehouse_path(self) -> Path:
        """The single DuckDB file that dbt builds into."""
        return self.warehouse_dir / "fundscope.duckdb"

    @property
    def transform_dir(self) -> Path:
        """The dbt project."""
        return self.project_root / "transform"

    @property
    def export_dir(self) -> Path:
        """JSON/Parquet the static site reads."""
        return self.project_root / "site" / "data"

    def ensure_dirs(self) -> None:
        for path in (self.raw_dir, self.warehouse_dir, self.export_dir):
            path.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    """Build settings, letting FUNDSCOPE_DATA_DIR override the data folder."""
    override = os.environ.get(DATA_DIR_ENV)
    data_dir = Path(override).expanduser().resolve() if override else PROJECT_ROOT / "data"
    return Settings(project_root=PROJECT_ROOT, data_dir=data_dir)
