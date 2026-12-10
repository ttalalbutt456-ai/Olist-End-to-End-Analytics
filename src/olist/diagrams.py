"""Architecture and star-schema diagrams (matplotlib, row counts read from the Gold tables).

The axes fill the whole figure with 1 data unit = 1 inch, so text line spacing can be set in points
and boxes are sized to their content (no overlapping lines).
"""
from __future__ import annotations

from pathlib import Path

import matplotlib.patches as mpatches

from .config import ARTIFACTS_DIR, GOLD_DIR
from .utils import read_delta
from .viz import INK, INK_2, SERIES, plt, save

OUT = ARTIFACTS_DIR / "plots" / "diagrams"
FACT_FILL, DIM_FILL, EDGE = "#E8F1FC", "#FFFFFF", "#9dc8f7"
MONO = "DejaVu Sans Mono"


def _canvas(w: float, h: float, title: str):
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    ax.text(0.3, h - 0.3, title, fontsize=14, fontweight="bold", color=INK, va="top")
    return fig, ax


def _box(ax, x, y_top, w, title, lines, fill, edge=EDGE, fs=9.0, title_fs=10.5, pad=0.14, min_h=0.0):
    """Draw a box whose height follows its content; returns (x, y_bottom, w, h)."""
    line_h = fs * 1.45 / 72
    h = max(min_h, pad + title_fs * 1.6 / 72 + len(lines) * line_h + pad)
    y = y_top - h
    ax.add_patch(mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.08",
                                         facecolor=fill, edgecolor=edge, linewidth=1.5))
    ax.text(x + pad, y_top - pad, title, fontsize=title_fs, fontweight="bold", color=INK, va="top")
    ty = y_top - pad - title_fs * 1.6 / 72
    for i, ln in enumerate(lines):
        ax.text(x + pad, ty - i * line_h, ln, fontsize=fs, color=INK_2, va="top", family=MONO)
    return x, y, w, h


def _arrow(ax, p1, p2, label=None, label_offset=(0, 0.12)):
    ax.annotate("", xy=p2, xytext=p1,
                arrowprops=dict(arrowstyle="-|>", color=INK_2, lw=1.3, shrinkA=0, shrinkB=0, mutation_scale=12))
    if label:
        ax.text((p1[0] + p2[0]) / 2 + label_offset[0], (p1[1] + p2[1]) / 2 + label_offset[1], label,
                fontsize=8.5, color=INK_2, ha="center", va="center",
                bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none"))


def star_schema_diagram() -> Path:
    counts = {n: len(read_delta(GOLD_DIR / n)) for n in ["dim_date", "dim_customer", "dim_seller", "dim_product",
                                                         "fact_orders", "fact_order_items"]}
    W, H = 14.0, 9.0
    fig, ax = _canvas(W, H, "Gold layer - star schema (two fact tables at explicit grains, shared dimensions)")
    fo = _box(ax, 4.9, 8.35, 4.2, f"fact_orders  ({counts['fact_orders']:,} rows)",
              ["grain: one row per order", "PK order_key (order_id kept)", "FK customer_key -> dim_customer",
               "FK purchase_date_key -> dim_date", "FK delivered_date_key (inactive)", "payment_value, order_value",
               "delivery_days, delay_days, is_late", "review_score, is_negative_review"], FACT_FILL, edge=SERIES[0])
    fi = _box(ax, 4.9, 3.15, 4.2, f"fact_order_items  ({counts['fact_order_items']:,} rows)",
              ["grain: one row per order line", "PK order_item_key", "(order_id, order_item_id) unique",
               "FK customer_key, seller_key", "FK product_key, purchase_date_key", "price, freight_value, item_total",
               "order flags for slicing only"], FACT_FILL, edge=SERIES[0])
    dc = _box(ax, 0.3, 5.55, 3.5, f"dim_customer  ({counts['dim_customer']:,})",
              ["PK customer_key", "customer_id (natural key)", "customer_unique_key",
               "city, state, region (RLS)", "lat / lng (zip centroid)", "Unknown member: key -1"], DIM_FILL)
    dd = _box(ax, 10.2, 5.55, 3.5, f"dim_date  ({counts['dim_date']:,})",
              ["PK date_key (yyyymmdd)", "date (marked date table)", "year, quarter, month",
               "year_month, day_name", "2016-01-01 .. 2018-12-31"], DIM_FILL)
    ds = _box(ax, 0.3, 2.2, 3.5, f"dim_seller  ({counts['dim_seller']:,})",
              ["PK seller_key", "seller_id (natural key)", "city, state, region", "Unknown member: key -1"], DIM_FILL)
    dp = _box(ax, 10.2, 2.2, 3.5, f"dim_product  ({counts['dim_product']:,})",
              ["PK product_key", "product_id (natural key)", "category EN / PT", "weight_band",
               "Unknown member: key -1"], DIM_FILL)
    # fact_orders -> shared dims (downwards); fact_order_items -> shared dims (upwards) and own dims (sideways)
    fo_x, fo_y, fo_w, fo_h = fo
    fi_x, fi_y, fi_w, fi_h = fi
    _arrow(ax, (fo_x, fo_y + 0.5), (dc[0] + dc[2], dc[1] + dc[3] - 0.35), "N:1")
    _arrow(ax, (fo_x + fo_w, fo_y + 0.5), (dd[0], dd[1] + dd[3] - 0.35), "N:1 (purchase; delivered inactive)",
           label_offset=(0.1, 0.22))
    _arrow(ax, (fi_x, fi_y + fi_h - 0.3), (dc[0] + dc[2], dc[1] + 0.35), "N:1")
    _arrow(ax, (fi_x + fi_w, fi_y + fi_h - 0.3), (dd[0], dd[1] + 0.35), "N:1")
    _arrow(ax, (fi_x, fi_y + 0.6), (ds[0] + ds[2], ds[1] + ds[3] / 2), "N:1")
    _arrow(ax, (fi_x + fi_w, fi_y + 0.6), (dp[0], dp[1] + dp[3] / 2), "N:1")
    ax.text(W / 2, 0.25, "Single-direction filters from dimensions to facts; no fact-to-fact relationship "
            "(order-level measures come from fact_orders, line-level from fact_order_items).",
            ha="center", fontsize=9, color=INK_2, style="italic")
    OUT.mkdir(parents=True, exist_ok=True)
    return save(fig, OUT / "star_schema.png")


def architecture_diagram() -> Path:
    W, H = 15.0, 4.1
    fig, ax = _canvas(W, H, "Architecture - medallion (Bronze / Silver / Gold) on Microsoft Fabric")
    cols = [("Source", ["Kaggle olistbr/", "brazilian-ecommerce", "9 CSV files", "1.55M rows"], "#FFFFFF"),
            ("Bronze", ["Lakehouse Files/landing", "-> Delta bronze_* tables", "raw text + lineage", "(_batch_id, _source_file)",
                        "Data Factory pipeline", "ForEach + Copy", "ingestion log + audit"], "#FBEFE6"),
            ("Silver", ["silver_* Delta tables", "typed, standardised", "de-duplicated", "(latest batch wins)",
                        "dq_* flags", "PySpark / pandas", "Great Expectations"], "#EEF2F6"),
            ("Gold", ["star schema", "fact_orders", "fact_order_items", "dim_customer / seller", "dim_product / date",
                      "GX gold suites", "ML feature table"], "#FFF6DD"),
            ("Consume", ["Power BI semantic model", "Direct Lake / Import", "DAX measures + RLS", "3-page report",
                         "EDA + statistics", "LightGBM / MLP", "MLflow + SHAP"], "#E8F1FC")]
    bw, gap, x0, top = 2.6, 0.32, 0.3, H - 0.85
    boxes = []
    for i, (title, lines, fill) in enumerate(cols):
        boxes.append(_box(ax, x0 + i * (bw + gap), top, bw, title, lines, fill, min_h=2.05))
    for a, b in zip(boxes, boxes[1:]):
        y = a[1] + a[3] / 2
        _arrow(ax, (a[0] + a[2], y), (b[0], y))
    ax.text(W / 2, 0.62, "Fabric workspace: lakehouse lh_olist (OneLake, Delta) | pipeline pl_ingest_olist_bronze | "
            "notebooks nb_01..nb_05 | semantic model | ML experiment", ha="center", fontsize=9.5, color=INK_2)
    ax.text(W / 2, 0.3, "Local reproduction: run_pipeline.py writes the same Delta tables (pandas + delta-rs); "
            "late data drops: run_pipeline.py --batch <folder>", ha="center", fontsize=9.5, color=INK_2)
    OUT.mkdir(parents=True, exist_ok=True)
    return save(fig, OUT / "architecture.png")
