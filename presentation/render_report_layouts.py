"""Draw the layout of each report page from the PBIR definition (visual type, title and position).

These images are LAYOUT DIAGRAMS generated from the report files - not screenshots of the rendered report.  The deck
uses real screenshots instead whenever `evidence/powerbi/page_<n>_<name>.png` exist.

    python presentation/render_report_layouts.py
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / "powerbi" / "OlistAnalytics" / "OlistAnalytics.Report" / "definition" / "pages"
OUT = ROOT / "presentation" / "presentation_assets"
FILL = {"card": "#e8f1fc", "multiRowCard": "#e8f1fc", "slicer": "#f2f2f2", "textbox": "#ffffff",
        "tableEx": "#fff4ec", "pivotTable": "#fff4ec"}
EDGE = {"card": "#257de0", "multiRowCard": "#257de0", "slicer": "#8c8c8c", "textbox": "#ffffff",
        "tableEx": "#f47230", "pivotTable": "#f47230"}
NAMES = {"card": "KPI card", "multiRowCard": "KPI list", "lineChart": "line chart", "clusteredBarChart": "bar chart",
         "clusteredColumnChart": "column chart", "tableEx": "table", "pivotTable": "matrix", "scatterChart": "scatter",
         "slicer": "slicer"}


def field_names(vis: dict) -> list[str]:
    out = []
    for proj in vis.get("query", {}).get("queryState", {}).values():
        for pr in proj.get("projections", []):
            f = pr["field"]
            k = next(iter(f))
            out.append(f[k].get("Property", k))
    return out


def render(pid: str, idx: int) -> Path:
    page = json.loads((PAGES / pid / "page.json").read_text(encoding="utf-8"))
    W, H = page["width"], page["height"]
    fig = plt.figure(figsize=(12.8, 7.2), dpi=110)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H + 24, 0)
    ax.axis("off")
    ax.add_patch(FancyBboxPatch((2, 2), W - 4, H - 4, boxstyle="round,pad=0,rounding_size=6", fc="#fafbfc", ec="#c9d1db"))
    for v in sorted((PAGES / pid / "visuals").glob("*/visual.json")):
        d = json.loads(v.read_text(encoding="utf-8"))
        pos, vis = d["position"], d["visual"]
        t = vis["visualType"]
        x, y, w, h = pos["x"], pos["y"], pos["width"], pos["height"]
        if t == "textbox":
            try:
                txt = vis["objects"]["general"][0]["properties"]["paragraphs"][0]["textRuns"][0]["value"]
            except (KeyError, IndexError, TypeError):
                txt = ""
            ax.text(x + 4, y + h / 2, txt[:110], fontsize=13 if h > 40 else 9, color="#14213d", va="center",
                    fontweight="bold" if h > 40 else "normal")
            continue
        ax.add_patch(FancyBboxPatch((x + 3, y + 3), w - 6, h - 6, boxstyle="round,pad=0,rounding_size=5",
                                    fc=FILL.get(t, "#ffffff"), ec=EDGE.get(t, "#257de0"), lw=1.2))
        try:
            title = vis["visualContainerObjects"]["title"][0]["properties"]["text"]["expr"]["Literal"]["Value"].strip("'")
        except (KeyError, IndexError):
            title = ""
        fields = field_names(vis)
        label = title or ", ".join(fields[:2])
        fs = 8.5 if w > 200 else 7.5
        ax.text(x + 10, y + 16, NAMES.get(t, t), fontsize=fs - 1, color="#5e5e5e", va="center")
        lim = int(w / 7.6)
        ax.text(x + 10, y + 32, label if len(label) <= lim else label[: lim - 1] + "…", fontsize=fs,
                color="#191919", va="center", fontweight="bold")
        if h > 90 and t not in ("card", "slicer"):
            extra = ", ".join(fields)
            lim2 = int(w / 6.2)
            ax.text(x + 10, y + 50, extra if len(extra) <= lim2 else extra[: lim2 - 1] + "…", fontsize=fs - 1.5,
                    color="#5e5e5e", va="center")
    ax.text(W - 8, H + 16, "Layout drawn from the PBIR report definition - not a screenshot", fontsize=9,
            color="#5e5e5e", ha="right", va="center", style="italic")
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"report_layout_{idx}_{pid}.png"
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    return out


def main() -> None:
    order = json.loads((PAGES / "pages.json").read_text(encoding="utf-8"))["pageOrder"]
    for i, pid in enumerate(order, 1):
        print("written", render(pid, i))


if __name__ == "__main__":
    main()
