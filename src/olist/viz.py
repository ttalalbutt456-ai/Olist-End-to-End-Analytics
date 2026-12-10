"""Shared chart style (one palette for notebooks, reports, deck and Power BI theme).

Palette = the validated reference categorical order (adjacent-pair CVD-safe), sequential blue,
reserved status colours.  Rules: single y-axis only, thin marks, recessive grid, text in ink
colours (never the series colour), legends for >=2 series.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}
NEUTRAL = "#9c9c9c"
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
BASE = "#c2c2c2"


def apply_style() -> None:
    plt.rcParams.update({
        "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight",
        "font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10,
        "axes.edgecolor": BASE, "axes.labelcolor": INK_2, "axes.titlecolor": INK,
        "axes.titlesize": 12, "axes.titleweight": "semibold", "axes.titlelocation": "left",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
        "axes.prop_cycle": matplotlib.cycler(color=SERIES),
        "xtick.color": INK_2, "ytick.color": INK_2, "legend.frameon": False,
        "lines.linewidth": 2.0, "patch.linewidth": 0,
    })


def brl(x, _=None) -> str:
    if abs(x) >= 1e6:
        return f"R${x/1e6:.1f}M"
    if abs(x) >= 1e3:
        return f"R${x/1e3:.0f}k"
    return f"R${x:.0f}"


def pct(x, _=None) -> str:
    return f"{x:.0%}"


BRL_FMT = FuncFormatter(brl)
PCT_FMT = FuncFormatter(pct)


def save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


apply_style()
