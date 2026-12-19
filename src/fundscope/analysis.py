"""Helpers shared by the notebooks in analysis/ (P7 on): read the warehouse, draw in the
house style, save figures.

    from fundscope import analysis as fa
    con = fa.warehouse()            # read-only DuckDB connection
    df = fa.sql("select ...")       # a query as a DataFrame
    fa.use_style()                  # light theme, serif type, recessive grid
    fa.save(fig, "f1_heatmap")      # analysis/figures/f1_heatmap.png

Colours follow one rule each (dataviz method): magnitude is one hue, light to dark
(GREENS, for heatmaps); identity is a fixed order of distinct hues (SERIES: direct plan
first, regular plan second, never swapped); reference lines and text use the neutral inks.
matplotlib is imported only inside the functions, so the package itself does not need it
(install it with the `analysis` extra).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import duckdb
import pandas as pd

from fundscope.config import PROJECT_ROOT, get_settings

FIGURES = PROJECT_ROOT / "analysis" / "figures"

INK = "#191919"  # primary text
MUTED = "#666666"  # secondary text, axes
GRID = "#e6e6e6"  # recessive grid
REFERENCE = "#9c9c9c"  # reference lines (50 %, y = x)
SURFACE = "#ffffff"
# identity, in a fixed order: slot 1 = direct plan, slot 2 = regular plan
SERIES = ("#257de0", "#f47230")
SINGLE = "#008a17"  # one series only: the house green
# magnitude: one hue, light (near 0) to dark (high) - the green heatmap ramp
GREENS = ("#edf7ee", "#c8e8cb", "#9dd5a3", "#6cbd76", "#3fa04d", "#1d7f2e", "#0b5c1c")


@lru_cache(maxsize=1)
def warehouse() -> duckdb.DuckDBPyConnection:
    """A read-only connection to the warehouse built by `fundscope build`.

    Read-only, so a notebook can stay open while nothing else writes; close the notebook
    (or restart its kernel) before running `fundscope build` again.
    """
    path = get_settings().warehouse_path
    if not Path(path).exists():
        raise FileNotFoundError(f"{path} not found: run `fundscope build` first")
    return duckdb.connect(str(path), read_only=True)


def sql(query: str) -> pd.DataFrame:
    return warehouse().sql(query).df()


def use_style() -> None:
    import matplotlib as mpl

    mpl.rcParams.update(
        {
            "figure.facecolor": SURFACE,
            "axes.facecolor": SURFACE,
            "savefig.facecolor": SURFACE,
            "figure.dpi": 110,
            "savefig.dpi": 160,
            "font.family": "serif",
            "font.serif": ["Georgia", "Cambria", "DejaVu Serif", "Times New Roman"],
            "font.size": 10.5,
            "axes.titlesize": 12.5,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "axes.labelcolor": MUTED,
            "axes.edgecolor": GRID,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "text.color": INK,
            "legend.frameon": False,
            "lines.linewidth": 2,
        }
    )


def green_cmap():
    """The sequential green ramp as a matplotlib colormap (light = low, dark = high)."""
    from matplotlib.colors import LinearSegmentedColormap

    return LinearSegmentedColormap.from_list("fundscope_greens", GREENS)


def ink_on(rgba) -> str:
    """Text colour that stays readable on a filled cell: white on dark greens."""
    r, g, b = rgba[:3]
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return SURFACE if luminance < 0.45 else INK


def save(fig, name: str) -> None:
    """Write a figure to analysis/figures/<name>.png (for the README and the site).

    Returns nothing, so a notebook cell that ends with it prints no path.
    """
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / f"{name}.png", bbox_inches="tight")


def pct(x: float, digits: int = 0) -> str:
    return f"{100 * x:.{digits}f} %"


def lakh(rupees: float) -> str:
    return f"Rs {rupees / 1e5:.2f} lakh"


__all__ = [
    "FIGURES",
    "GREENS",
    "SERIES",
    "SINGLE",
    "green_cmap",
    "ink_on",
    "lakh",
    "pct",
    "save",
    "sql",
    "use_style",
    "warehouse",
]
