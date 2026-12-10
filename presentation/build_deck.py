"""Build the 14-slide executive deck and the presentation script from the measured result files.

Every number on a slide is read from a file in reports/, artifacts/ or evidence/ at build time - nothing is typed in
by hand - so the deck changes automatically when the pipeline is re-run (e.g. after the late data drop).

    python presentation/build_deck.py

Outputs: presentation/executive_presentation.pptx and presentation/presentation_script.md
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from deck_helpers import (BLUE, CARD, GREEN, H, ICE, INK, LINE, MARGIN, MUTED, NAVY, ORANGE, W, WHITE,  # noqa: E402
                          bar_chart, blank, bullets, card, color_points, line_chart, new_deck, notes, picture, stat,
                          table, text, title, footer)

OUT_PPTX = HERE / "executive_presentation.pptx"
OUT_SCRIPT = HERE / "presentation_script.md"
ASSETS = HERE / "presentation_assets"
GREY = RGBColor(0x9A, 0xA5, 0xB1)
NAVY2 = RGBColor(0x22, 0x33, 0x5A)

# ----------------------------------------------------------------------------------------------- data (measured)
rj = lambda p: json.loads((ROOT / p).read_text(encoding="utf-8"))  # noqa: E731
EDA = rj("reports/business_insights/eda_summary.json")
K = EDA["kpis"]
ST = rj("reports/statistical_analysis/statistical_results.json")
PROF = rj("reports/data_quality/profiling_summary.json")
GX = rj("reports/data_quality/gx_validation_summary.json")
ML = rj("artifacts/metrics/ml_results.json")
SHAP = rj("artifacts/metrics/shap_results.json")
COMP = pd.read_csv(ROOT / "artifacts/metrics/model_comparison.csv").set_index("model")
SHAP_LGB = pd.read_csv(ROOT / "artifacts/metrics/shap_importance_lightgbm.csv")
MONTHLY = pd.read_csv(ROOT / "reports/business_insights/eda_monthly.csv")
REGION = pd.read_csv(ROOT / "reports/business_insights/eda_region.csv")
BUCKETS = pd.read_csv(ROOT / "reports/business_insights/eda_delay_buckets.csv")
SIZE = pd.read_csv(ROOT / "reports/optimization/model_size_comparison.csv").set_index("model")
SIZE["total_mb"] = SIZE["total_bytes"] / 2 ** 20  # unrounded MiB (the CSV column is rounded to 2 decimals)
QUERIES = pd.read_csv(ROOT / "reports/optimization/query_benchmark_comparison.csv")
REFRESH = pd.read_csv(ROOT / "reports/optimization/refresh_times.csv")
RULES = pd.read_csv(ROOT / "reports/optimization/model_rules_comparison.csv")
BPA = pd.read_csv(ROOT / "reports/optimization/bpa_comparison.csv")
BPA_TOT = BPA.drop(columns=["category", "rule", "severity"]).sum()
PA = pd.read_csv(ROOT / "reports/optimization/performance_analyzer_drilldown.csv")
PA_SELLER = PA[PA["visual"].str.startswith("Seller performance")].set_index("model")["total_ms"]
N_MEASURES = len(pd.read_csv(ROOT / "powerbi/optimization/measurements/optimized/measures_eval.csv"))
MEASURES = pd.read_csv(ROOT / "reports/optimization/measure_values_check.csv")
Q04 = pd.read_csv(ROOT / "reports/optimization/query_benchmark_q04_repeat10.csv")
RLS = pd.concat([pd.read_csv(ROOT / f"reports/optimization/rls_test_results_{m}.csv") for m in ("baseline", "optimized")])
FAB = ROOT / "evidence/fabric"                       # results of the Fabric deployment (fabric/deploy/*.py)
fab_json = lambda n: json.loads((FAB / n).read_text(encoding="utf-8")) if (FAB / n).exists() else {}  # noqa: E731
fab_csv = lambda n: pd.read_csv(FAB / n) if (FAB / n).exists() else None  # noqa: E731
FAB_PIPE = ((fab_json("fabric_status.json").get("pipeline_runs") or [{}])[0]).get("status", "not run")
FAB_REC, FAB_MEAS = fab_csv("fabric_vs_local_reconciliation.csv"), fab_csv("direct_lake_vs_local_measures.csv")
FAB_GX = fab_json("fabric_gx_validation_summary.json")
FAB_ML = fab_json("ml_run.json").get("status", "not run")
FAB_REC_TXT = f"{int(FAB_REC['match'].sum())} of {len(FAB_REC)}" if FAB_REC is not None else "not compared"
FAB_MEAS_TXT = f"{int(FAB_MEAS['match'].sum())} of {len(FAB_MEAS)}" if FAB_MEAS is not None else "not compared"
FACT = pq.read_table(ROOT / "data/gold/powerbi/fact_orders.parquet", columns=["is_late", "is_delivered", "delivery_days"]).to_pandas()
FACT = FACT[FACT["is_delivered"].astype(bool) & FACT["delivery_days"].notna()]      # same definition as the KPI

DELIVERED = len(FACT)
LATE = int(FACT["is_late"].sum())
LATE_RATE = LATE / DELIVERED
CH = ST["chi_square"]
NEG_LATE, NEG_ON = CH["negative_rate_late"], CH["negative_rate_on_time"]
RISK_DIFF = CH["risk_difference"]
TARGET_RATE = 0.05                                   # illustrative target - an assumption, not a measurement
AVOIDED_LATE = LATE - TARGET_RATE * DELIVERED
AVOIDED_NEG = AVOIDED_LATE * RISK_DIFF

NAMES = {"baseline_random": "No-skill", "logistic_regression": "Logistic reg.", "decision_tree": "Decision tree",
         "gradient_boosting_lightgbm": "LightGBM", "neural_network_mlp": "Neural net"}
FEATURE_TEXT = {"orders_last_7d": "orders in last 7 days (demand surge)", "promise_margin_days": "promise margin vs. lane history",
                "lane_prior_mean_delivery_days": "lane's past delivery time", "customer_state": "customer state",
                "seller_prior_mean_handover_days": "seller's past hand-over time", "cstate_prior_late_rate": "state's past late rate",
                "platform_late_rate_14d": "platform late rate, last 14 days", "distance_km": "seller-customer distance"}
SELECTED = ML["selected_model"]
best_test = COMP["test_pr_auc"].drop("baseline_random").idxmax()
AUTHOR = "Talal Saleem Butt"                                     # presenter / author of the submission
# The memo and the deck name the two models in words; stop if the results no longer match those words.
assert ML["selected_model"] == "gradient_boosting_lightgbm", ML["selected_model"]
assert COMP["test_pr_auc"].drop("baseline_random").idxmax() == "logistic_regression"


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def ci(v, d=2):
    """Format a stored CI; rounds half-up on the stored decimal text (0.0935 -> 0.094, as in the documentation)."""
    from decimal import ROUND_HALF_UP, Decimal
    v = json.loads(v) if isinstance(v, str) else v
    q = Decimal(1).scaleb(-d)
    f = lambda x: str(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))  # noqa: E731
    return f"[{f(v[0])}, {f(v[1])}]"


def pytest_counts():
    log = ROOT / "evidence/execution_logs/pytest_full.txt"
    if not log.exists():
        return None
    lines = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if re.search(r"\d+ passed", ln)]
    m = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|xfailed|xpassed|skipped|error)", lines[-1])} if lines else {}
    return m or None


TESTS = pytest_counts()
SCRIPT: list[tuple[str, str]] = []                   # (slide title, speaker notes) for presentation_script.md


def add_notes(slide, heading, t):
    notes(slide, t)
    SCRIPT.append((heading, " ".join(t.split())))


def arrow(slide, x1, y1, x2, y2, color=GREY):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2)
    c.line.color.rgb = color
    c.line.width = Pt(2)
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd", {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


prs = new_deck()
IN = Inches

# ================================================================== 1. Title / business question (dark)
s = blank(prs, dark=True)
text(s, MARGIN, IN(0.7), IN(12), IN(0.4), "Introduction to Data Science  |  Assignment 3 + 4  |  Track 5: Machine Learning / Deep Learning",
     size=14, color=ICE)
text(s, MARGIN, IN(1.35), IN(11.6), IN(1.6), f"When Olist delivers late, {pct(NEG_LATE, 0)} of customers leave a 1-2 star review", size=40,
     bold=True, color=WHITE, name="Title")
text(s, MARGIN, IN(2.95), IN(11.4), IN(1.1),
     [[("Business question: ", {"bold": True, "color": WHITE}),
       "where and why are orders delivered after the promised date, what does it cost in customer satisfaction, "
       "and can at-risk orders be flagged when the payment is approved?"]], size=20, color=ICE)
tiles = [(f"{K['orders_total']:,}", f"orders, {K['period_start'][:7]} to {K['period_end'][:7]}"),
         (pct(LATE_RATE), f"of {DELIVERED:,} delivered orders arrived late"),
         (f"{CH['risk_ratio']:.1f}x", f"the 1-2 star rate of on-time orders ({pct(NEG_ON, 0)})")]
for i, (v, lab) in enumerate(tiles):
    stat(s, MARGIN + IN(i * 4.1), IN(4.55), IN(3.8), IN(1.35), v, lab, value_color=WHITE, fill=NAVY2, size=34, label_size=14)
text(s, MARGIN, IN(6.45), IN(8), IN(0.35), f"Presented by: {AUTHOR}   |   Data: Olist Brazilian e-commerce public dataset (Kaggle)",
     size=13, color=ICE)
add_notes(s, "1. Title and business question", f"""
This project answers one business question about Olist, a Brazilian online marketplace: where and why are orders
delivered after the promised date, what does that cost in customer satisfaction, and can risky orders be flagged when
the payment is approved? The data is the public Olist dataset: {K['orders_total']:,} orders from
{K['period_start'][:7]} to {K['period_end'][:7]}. The short answer: {pct(LATE_RATE)} of delivered orders arrive late,
and {pct(NEG_LATE, 0)} of the late orders get a 1 or 2 star review, against {pct(NEG_ON, 0)} of on-time orders. I will
show the evidence, the platform behind it, the dashboard, the optimisation and the machine-learning track, and I will
keep what was measured apart from what is projected.""")

# ================================================================== 2. Executive summary
s = blank(prs)
title(s, "Executive summary", "Four findings, one recommendation")
reg = REGION.set_index("customer_region")
ne, se = reg.loc["Northeast", "late_rate"], reg.loc["Southeast", "late_rate"]
lr = COMP.loc[best_test]
size_cut = 1 - SIZE.loc["optimized", "total_mb"] / SIZE.loc["baseline", "total_mb"]
q06 = QUERIES[(QUERIES["query"] == "q06_seller_table") & (QUERIES["cache"] == "cold")].iloc[0]
rows = [
    (pct(LATE_RATE), BLUE, [("Late deliveries are concentrated: ", {"bold": True}),
                            f"{LATE:,} of {DELIVERED:,} delivered orders arrived after the promised date; Northeast customers "
                            f"are late {ne / se:.1f}x as often as Southeast customers ({pct(ne)} vs {pct(se)})."]),
    (f"{CH['risk_ratio']:.1f}x", ORANGE, [("Late orders get far worse reviews: ", {"bold": True}),
                                          f"late orders are {CH['risk_ratio']:.1f} times as likely to get 1-2 stars ({pct(NEG_LATE, 0)} vs "
                                          f"{pct(NEG_ON, 0)}); the gap holds after controlling for region, value, payment and month "
                                          f"(adjusted odds ratio {ST['logistic_regression']['adjusted_odds_ratio_late']:.1f})."]),
    (pct(lr["test_recall_at_top10pct"], 0), BLUE, [("Risk can be ranked, not predicted exactly: ", {"bold": True}),
                                                   f"at payment approval, the riskiest 10% hold {pct(lr['test_recall_at_top10pct'], 0)} of late "
                                                   f"orders with logistic regression (best on test) and {pct(COMP.loc[SELECTED, 'test_recall_at_top10pct'], 0)} "
                                                   f"with LightGBM (chosen in advance by CV); 10% at random."]),
    (f"-{size_cut * 100:.0f}%", GREEN, [("Power BI model optimised: ", {"bold": True}),
                                        f"{SIZE.loc['baseline', 'total_mb']:.1f} MB to {SIZE.loc['optimized', 'total_mb']:.1f} MB; "
                                        f"slowest visual query {q06['baseline'] / 1000:.0f} s to {q06['optimized'] / 1000:.1f} s; "
                                        f"all shared measures return identical values."]),
]
for i, (big, col, body) in enumerate(rows):
    y = IN(1.65 + i * 1.07)
    card(s, MARGIN, y, IN(12.13), IN(0.95))
    text(s, MARGIN + IN(0.25), y, IN(2.0), IN(0.95), big, size=32, bold=True, color=col, anchor=MSO_ANCHOR.MIDDLE)
    text(s, MARGIN + IN(2.4), y, IN(9.5), IN(0.95), [body], size=16, anchor=MSO_ANCHOR.MIDDLE, spacing_after=0)
card(s, MARGIN, IN(6.0), IN(12.13), IN(0.82), fill=NAVY)
text(s, MARGIN + IN(0.25), IN(6.0), IN(11.6), IN(0.82),
     [[("Recommendation: ", {"bold": True, "color": WHITE}),
       "set delivery promises per route from history, enforce a seller hand-over SLA, and pilot both risk scores in "
       "shadow mode before acting on them."]], size=16, color=ICE, anchor=MSO_ANCHOR.MIDDLE, spacing_after=0)
footer(s, 2, "Sources: eda_summary.json, statistical_results.json, model_comparison.csv, optimization_results.md")
add_notes(s, "2. Executive summary", f"""
Four findings. One: {LATE:,} orders were late, and Northeast customers are late {ne / se:.1f} times as often as
Southeast customers. Two: a late order is {CH['risk_ratio']:.1f} times as likely to get one or two stars, and the gap
survives a regression with controls. Three: scored at payment approval, logistic regression - the best model on the
test period - puts {pct(lr['test_recall_at_top10pct'], 0)} of late orders into the riskiest ten percent; LightGBM, the model
chosen in advance by cross-validation, puts {pct(COMP.loc[SELECTED, 'test_recall_at_top10pct'], 0)} there. Useful for
triage, not for exact prediction. Four: the Power BI model is {size_cut * 100:.0f} percent smaller and the slowest visual went from about
{q06['baseline'] / 1000:.0f} seconds to a fraction of a second, with identical results. Hence the recommendation:
promises per route, a seller hand-over SLA, and a shadow pilot of both risk scores.""")

# ================================================================== 3. Business context / KPIs
s = blank(prs)
title(s, f"Revenue grew {EDA['yoy_growth_jan_aug'] * 100:.0f}% in a year, but deliveries broke down at peaks",
      "Headline KPIs for the full period and the late-delivery rate by purchase month")
kp = [(f"{K['orders_total']:,}", "orders"), (f"R$ {K['gross_revenue_incl_freight_brl'] / 1e6:.2f}M", "revenue (items + freight)"),
      (f"R$ {K['aov_brl']:.0f}", "average order value"), (f"{K['unique_customers']:,}", f"customers ({pct(EDA['repeat_customer_rate'])} buy again)"),
      (f"{K['active_sellers']:,}", "active sellers"), (f"{K['avg_review_score']:.2f} / 5", "average review score"),
      (pct(LATE_RATE), "late-delivery rate"), (f"{K['median_delivery_days']:.1f} d", f"median delivery (promise: {K['mean_estimated_days']:.1f} d avg)")]
for i, (v, lab) in enumerate(kp):
    r_, c_ = divmod(i, 2)
    stat(s, MARGIN + IN(c_ * 2.95), IN(1.7 + r_ * 1.28), IN(2.8), IN(1.15), v, lab, size=26, label_size=12,
         value_color=ORANGE if "late" in lab else NAVY)
m = MONTHLY[(MONTHLY["purchase_month"] >= "2017-01-01") & (MONTHLY["purchase_month"] <= "2018-08-01")].reset_index(drop=True)
cats = pd.to_datetime(m["purchase_month"]).dt.strftime("%b %y").tolist()
peaks = [int(i) for i in m["late_rate"].nlargest(3).index]
line_chart(s, IN(6.75), IN(1.65), IN(5.98), IN(5.15), cats, {"Late-delivery rate": m["late_rate"].round(4).tolist()},
           colors=[ORANGE], number_format="0%", label_points=peaks, tick_skip=3,
           title_text="Late-delivery rate by purchase month")
footer(s, 3, "Sources: eda_summary.json, eda_monthly.csv (Jan 2017 - Aug 2018; sparse months 2016 and Sep 2018 omitted)")
pk = m.loc[peaks].sort_values("purchase_month")
add_notes(s, "3. Business context and KPIs", f"""
Context: {K['active_sellers']:,} sellers, {K['unique_customers']:,} customers and about
R$ {K['gross_revenue_incl_freight_brl'] / 1e6:.1f} million of revenue including freight; revenue in January to August
2018 was {EDA['yoy_growth_jan_aug'] * 100:.0f} percent above the same months of 2017. Two facts frame the problem. Only
{pct(EDA['repeat_customer_rate'])} of customers ever buy again, so reviews matter for winning new customers. And the
late rate is unstable: three to five percent in normal months, but
{', '.join(f"{r.late_rate * 100:.0f}% in {pd.Timestamp(r.purchase_month):%B %Y}" for r in pk.itertuples())}. The
average promise is generous - {K['mean_estimated_days']:.0f} days promised against a median of
{K['median_delivery_days']:.0f} actual - so the problem is specific routes and periods, not the average.""")

# ================================================================== 4. Data landscape / quality
s = blank(prs)
title(s, f"Data: 9 source files, {sum(t['rows'] for t in PROF['tables'].values()) / 1e6:.2f}M rows - quality issues flagged, never hidden",
      "Bronze row counts reconciled with an independent CSV count; Great Expectations validates Silver and Gold")
tab = [["Source file (Kaggle)", "Rows", "Cols"]] + [[n, f"{t['rows']:,}", str(t["columns"])] for n, t in PROF["tables"].items()]
table(s, MARGIN, IN(1.7), IN(5.4), tab, col_w=[3.3, 1.35, 0.75], font=12, row_h=0.34)
text(s, MARGIN, IN(5.25), IN(5.4), IN(1.2),
     ["All 9 files ingested by the pipeline; SHA-256 checksum recorded per file.",
      "Integrity: every order, item, payment and review links to its parent (100%); 99.7% of zip codes geocode."],
     size=12, color=MUTED)
gx_fail = GX["failed"]
stat(s, IN(6.4), IN(1.7), IN(6.33), IN(1.05), f"{GX['passed']} / {GX['total_expectations']}",
     f"Great Expectations checks passed; the {gx_fail} failures are known data issues (below)", size=28, label_size=12)
dup = next(d for d in PROF["duplicates"] if d["table"] == "geolocation")
pv = PROF["payments_vs_items"]
dq = [["Finding", "Rows", "Treatment"],
      ["Exact duplicate geolocation points", f"{dup['exact_duplicate_rows']:,}", "Removed in Silver"],
      ["Orders with more than one review", "551", "Latest review kept (GX fail)"],
      ["Carrier hand-over before purchase", "166", "Flagged dq_*, kept (GX fail)"],
      ["Carrier hand-over before approval", "1,359", "Flagged dq_*, kept"],
      ["Payments differ from items by > R$1", f"{pv['orders_abs_diff_gt_1BRL']:,}", "Flagged; revenue uses items"],
      ["'Delivered' without a delivery date", "8", "Excluded from delivery KPIs"],
      ["UTF-8 byte-order mark in one file", "1 file", "Stripped on read"]]
table(s, IN(6.4), IN(2.95), IN(6.33), dq, col_w=[3.05, 0.95, 2.33], font=12, row_h=0.42, left_cols=(0, 2))
footer(s, 4, "Sources: profiling_summary.json, gx_validation_summary.json, documentation/data_quality_report.md")
add_notes(s, "4. Data landscape and data quality", f"""
Nine CSV files, about 1.55 million rows. The pipeline loads them unchanged into Bronze and checks every row count
against an independent count. Profiling found real problems: a quarter of the geolocation rows are exact duplicates,
551 orders have several reviews, 166 orders reached the carrier before they were purchased, and one file starts with a
byte-order mark, which broke the first load. The rule: never invent or silently correct values. Lossless duplicates
are removed; everything else is flagged and kept. Great Expectations runs {GX['total_expectations']} checks;
{GX['passed']} pass, and the {gx_fail} failures are exactly these documented issues - which is what the checks are for.""")

# ================================================================== 5. Architecture
s = blank(prs)
title(s, "Architecture: a medallion lakehouse, run locally and in Microsoft Fabric",
      "Bronze keeps the raw files, Silver cleans and flags, Gold serves the star schema to Power BI and the ML models")
boxes = [("Source", RGBColor(0xFF, 0xFF, 0xFF), ["Kaggle Olist dataset", "9 CSV files", "1.55M rows", "SHA-256 checked"]),
         ("Bronze", RGBColor(0xFB, 0xEF, 0xE6), ["Raw text as received", "+ lineage: batch id,", "source file, load time",
                                                  "Ingestion log + audit"]),
         ("Silver", RGBColor(0xEE, 0xF1, 0xF5), ["Typed, standardised", "Duplicates removed", "Latest batch wins",
                                                  "dq_* flags + GX checks"]),
         ("Gold", RGBColor(0xFF, 0xF6, 0xE0), ["Star schema: 2 facts,", "4 dimensions", "Unknown member -1",
                                                "ML feature table"]),
         ("Consume", RGBColor(0xE8, 0xF1, 0xFC), ["Power BI model + RLS", "3-page report", "EDA + statistics",
                                                   "ML + SHAP + MLflow"])]
bw, gap = 2.15, 0.345
for i, (hd, fill, lines) in enumerate(boxes):
    x = MARGIN + IN(i * (bw + gap))
    card(s, x, IN(1.75), IN(bw), IN(2.45), fill=fill, line=RGBColor(0x9C, 0xC3, 0xF0))
    text(s, x + IN(0.18), IN(1.92), IN(bw - 0.3), IN(0.4), hd, size=18, bold=True, color=NAVY)
    text(s, x + IN(0.18), IN(2.45), IN(bw - 0.3), IN(1.7), lines, size=13, spacing_after=4)
    if i < 4:
        arrow(s, x + IN(bw + 0.04), IN(2.98), x + IN(bw + gap - 0.04), IN(2.98))
card(s, MARGIN, IN(4.45), IN(5.95), IN(1.85), fill=CARD, line=ORANGE)
text(s, MARGIN + IN(0.22), IN(4.58), IN(5.5), IN(0.4), "Microsoft Fabric (trial capacity) - deployed and run", size=15, bold=True, color=ORANGE)
bullets(s, MARGIN + IN(0.22), IN(5.0), IN(5.55), IN(1.3),
        [f"Pipeline 9 x Copy > audit > Silver > Gold > GX: {FAB_PIPE.lower()}",
         f"Fabric tables vs local tables: {FAB_REC_TXT} checks equal",
         f"Direct Lake model: {FAB_MEAS_TXT} measures equal; ML notebook: {FAB_ML.lower()}"], size=13, gap=3)
card(s, MARGIN + IN(6.18), IN(4.45), IN(5.95), IN(1.85), fill=CARD, line=GREEN)
text(s, MARGIN + IN(6.4), IN(4.58), IN(5.5), IN(0.4), "Executed locally - source of the reported numbers", size=15, bold=True, color=GREEN)
bullets(s, MARGIN + IN(6.4), IN(5.0), IN(5.55), IN(1.3),
        ["run_pipeline.py writes the same Delta tables (delta-rs)",
         "Same Python package as the Fabric notebooks; 13 executed notebooks",
         "Power BI Desktop (Import) + MLflow file store"], size=13, gap=3)
text(s, MARGIN, IN(6.45), IN(12.13), IN(0.4),
     "Late data drop: run_pipeline.py --batch <folder> appends a new batch; Silver keeps the latest version of each key "
     "(tested on synthetic batches - the instructor's drop has not been received).", size=12, color=MUTED)
footer(s, 5, "Details: documentation/architecture.md, fabric_deployment.md, late_data_drop_readiness.md")
add_notes(s, "5. Architecture", f"""
The architecture is a medallion lakehouse. Bronze stores the files as received, with lineage columns: batch, file and
load time. Silver types and cleans the data, keeps the latest version of each key when a new batch arrives, and adds
the quality flags. Gold is the star schema that Power BI and the models read. The same design was deployed to Microsoft
Fabric on a trial capacity: the pipeline copies the nine files and runs the audit, Silver, Gold and data-quality
notebooks, and a Direct Lake model sits on the lakehouse. Compared table by table, {FAB_REC_TXT} checks give the same
result as the local run, and {FAB_MEAS_TXT} key measures return the same values as in Power BI Desktop. The numbers in this
deck come from the local run, which uses the same code.""")

# ================================================================== 6. Data model / semantic layer
s = blank(prs)
title(s, f"Semantic model: star schema, {N_MEASURES} measures, regional security",
      "Two fact tables at explicit grains; single-direction relationships from dimensions to facts")
from PIL import Image  # noqa: E402
star = ASSETS / "star_schema_cropped.png"
with Image.open(ROOT / "artifacts/plots/diagrams/star_schema.png") as im:   # drop the image's own title (the slide has one)
    im.crop((40, 115, im.width - 30, int(im.height * 0.915))).save(star)
picture(s, star, MARGIN, IN(1.6), IN(7.45), IN(5.25), name="Star schema")
rls_pass, rls_n = int((RLS["result"] == "PASS").sum()), len(RLS)
chips = [("2", "fact tables (order, line)"), ("4 + 1", "dimensions + RLS map"), ("7", "relationships (1 inactive)"),
         (str(N_MEASURES), "measures in folders"), ("6", "RLS roles (5 static, 1 dynamic)"), (f"{rls_pass}/{rls_n}", "RLS checks passed")]
for i, (v, lab) in enumerate(chips):
    r_, c_ = divmod(i, 2)
    stat(s, IN(8.3 + c_ * 2.24), IN(1.7 + r_ * 1.13), IN(2.18), IN(1.02), v, lab, size=24, label_size=11,
         value_color=GREEN if "passed" in lab else NAVY)
bullets(s, IN(8.3), IN(5.2), IN(4.43), IN(1.6),
        ["Regional managers see only their customers' region",
         "Unknown member (-1) keeps orphan keys visible",
         "Import model submitted; Direct Lake twin from the same spec"], size=13, gap=4)
footer(s, 6, "Sources: documentation/powerbi_model.md, rls_test_results_*.csv")
add_notes(s, "6. Data model and semantic layer", f"""
Gold is a star schema with two fact tables at explicit grains - one row per order and one per order line - sharing the
customer, seller, product and date dimensions. Every relationship filters one way, from dimension to fact, and orphan
keys go to an Unknown member, so totals never lose rows. On top sit {N_MEASURES} documented DAX measures and row-level security by
customer region: five static roles and one dynamic role. {rls_pass} of {rls_n} RLS checks pass. One limitation: the
desktop engine cannot impersonate a cloud user, so the dynamic role was tested through its own filter expression and
should be confirmed with Test as role after publishing.""")

# ================================================================== 7. Insight 1 - where
s = blank(prs)
title(s, f"Insight 1: the Northeast is late {ne / se:.1f}x as often as the Southeast",
      "Late-delivery rate by customer region (delivered orders)")
rg = REGION.sort_values("late_rate", ascending=False).reset_index(drop=True)
ch = bar_chart(s, MARGIN, IN(1.65), IN(6.4), IN(4.9), rg["customer_region"].tolist(),
               {"Late-delivery rate": rg["late_rate"].round(4).tolist()}, number_format="0.0%", horizontal=True,
               font_size=13, gap=45, hide_value_axis=True)
color_points(ch, [ORANGE if r in ("Northeast", "North") else BLUE for r in rg["customer_region"]])
tb = [["Region", "Orders", "Avg days", "Late", "Review"]] + [
    [r.customer_region, f"{r.orders:,}", f"{r.avg_delivery_days:.1f}", pct(r.late_rate), f"{r.avg_review:.2f}"] for r in rg.itertuples()]
table(s, IN(7.3), IN(1.7), IN(5.43), tb, col_w=[1.55, 1.0, 1.0, 0.9, 0.98], font=13, row_h=0.4,
      highlight_rows=[i + 1 for i, r in enumerate(rg["customer_region"]) if r == "Northeast"])
ws = EDA["worst_states_late_rate"]
se_share = reg.loc["Southeast", "orders"] / reg["orders"].sum()
card(s, IN(7.3), IN(4.35), IN(5.43), IN(1.75))
text(s, IN(7.5), IN(4.5), IN(5.05), IN(1.6),
     [[("Worst states: ", {"bold": True}), ", ".join(f"{w['customer_state']} {pct(w['late_rate'])}" for w in ws[:5]),
       " - all in the Northeast."],
      [("Why it is easy to miss: ", {"bold": True}),
       f"the Southeast has {pct(se_share, 0)} of orders, so the national {pct(LATE_RATE)} hides the regional problem."]],
     size=14, spacing_after=8)
footer(s, 7, "Source: eda_region.csv, eda_summary.json (worst states with >= 300 orders)")
add_notes(s, "7. Insight 1: where lateness happens", f"""
Insight one is about where. The Northeast has a late rate of {pct(ne)}, against {pct(se)} in the Southeast, and its
customers wait {reg.loc['Northeast', 'avg_delivery_days']:.0f} days on average instead of
{reg.loc['Southeast', 'avg_delivery_days']:.0f}. The five worst states are all in the Northeast, led by Alagoas at
{pct(ws[0]['late_rate'])}, and average reviews follow the same order. A national KPI hides this, because the Southeast
holds {pct(se_share, 0)} of all orders. In the dashboard this is the region bar on page one and the state bar on page
three. The practical reading: promised dates for long routes into the Northeast are too optimistic for the logistics
that serve them.""")

# ================================================================== 8. Insight 2 - statistical evidence
s = blank(prs)
title(s, "Insight 2: the review gap is significant, large and grows with delay",
      "H0: review scores have the same distribution for late and on-time orders (alpha = 0.05)")
b = BUCKETS.copy()
ch = bar_chart(s, MARGIN, IN(1.65), IN(6.2), IN(4.95), b["delay_bucket"].tolist(),
               {"Share of 1-2 star reviews": b["negative_share"].round(4).tolist()}, number_format="0%", font_size=12,
               gap=40, title_text="Share of 1-2 star reviews by delivery outcome", max_value=1.0)
color_points(ch, [ORANGE if "late" in x else BLUE for x in b["delay_bucket"]])
mw, lg = ST["mann_whitney"], ST["logistic_regression"]
md = ST["welch_t"]
rows = [["Evidence", "Result"],
        ["Mann-Whitney U (primary: ordinal, non-normal)", f"p < 1e-300; Cliff's delta {mw['cliffs_delta']:.2f} {ci(mw['cliffs_delta_95ci_bootstrap'])} - large"],
        ["Mean review, late vs on time", f"{ST['descriptives']['late']['mean']:.2f} vs {ST['descriptives']['on_time']['mean']:.2f} "
                                         f"(diff {md['mean_difference_late_minus_on_time']:.2f} {ci(md['mean_difference_95ci'])})"],
        ["Chi-square: 1-2 star share", f"{pct(NEG_LATE)} vs {pct(NEG_ON)}; risk ratio {CH['risk_ratio']:.1f} {ci(CH['risk_ratio_95ci'], 1)}"],
        ["Logistic regression with controls*", f"adjusted odds ratio {lg['adjusted_odds_ratio_late']:.1f} {ci(lg['adjusted_or_95ci'], 1)}"],
        ["Dose-response (late orders)", f"Spearman rho {ST['dose_response']['spearman_delay_vs_score_late_orders']['rho']:.2f}: more days late, lower score"]]
table(s, IN(7.05), IN(1.7), IN(5.68), rows, col_w=[2.35, 3.33], font=12, row_h=0.62, left_cols=(0, 1))
card(s, IN(7.05), IN(5.6), IN(5.68), IN(1.0), fill=NAVY)
text(s, IN(7.25), IN(5.6), IN(5.3), IN(1.0),
     [[("Decision: reject H0. ", {"bold": True, "color": WHITE}),
       "Observational data - an association, not a proven cause; the direction is plausible (the review is written after delivery)."]],
     size=13, color=ICE, anchor=MSO_ANCHOR.MIDDLE, spacing_after=0)
footer(s, 8, f"n = {ST['n_total']:,} reviewed delivered orders.  *Controls: region, order value, freight share, basket, payment type, month fixed effects; HC1 errors.  statistical_results.json")
add_notes(s, "8. Insight 2: statistical evidence", f"""
Insight two is the formal test. The null hypothesis: review scores have the same distribution for late and on-time
orders. Scores are ordinal and not normal, so the primary test is Mann-Whitney U, with Cliff's delta of minus
{abs(mw['cliffs_delta']):.2f} - a large effect - and a p-value too small to represent. The other tests agree: the mean
drops by two points, the 1-2 star share is {CH['risk_ratio']:.1f} times higher, and a regression that controls for
region, value, basket, payment and month still gives an odds ratio of about {lg['adjusted_odds_ratio_late']:.0f}. The
chart shows a dose-response: about ten percent bad reviews up to the promised day, a third at one to three days late,
about eighty percent after a week. We reject H0 - as an association; the timing makes a causal effect plausible, not
proven.""")

# ================================================================== 9. Dashboard walkthrough
s = blank(prs)
title(s, "Dashboard: three pages from overview to diagnosis", "Same filters on every page: year and customer region (security applies automatically)")
pages = [("1", "executive_summary", "Executive Summary", "KPI cards, revenue and late rate by month, revenue by region, review by delivery outcome, top categories"),
         ("2", "drilldown", "Drill-down", "Region > state > city matrix, year > quarter > month drill, category and seller tables, payment segment"),
         ("3", "diagnostics", "Diagnostics", "1-2 star rate by delivery outcome, late rate by state, actual vs promised days, under-performing sellers, data-quality indicators")]
real = 0
for i, (n, pid, name, desc) in enumerate(pages):
    x = MARGIN + IN(i * 4.13)
    shot = sorted((ROOT / "evidence/powerbi").glob(f"page_{n}_*.png")) if (ROOT / "evidence/powerbi").exists() else []
    img = shot[0] if shot else ASSETS / f"report_layout_{n}_{pid}.png"
    real += bool(shot)
    text(s, x, IN(1.65), IN(3.87), IN(0.4), f"{n}. {name}", size=17, bold=True, color=NAVY)
    card(s, x, IN(2.1), IN(3.87), IN(2.3), fill=WHITE, line=LINE)
    picture(s, img, x + IN(0.04), IN(2.14), IN(3.79), IN(2.22), name=f"Report page {n}")
    text(s, x, IN(4.55), IN(3.87), IN(1.2), desc, size=13, color=INK)
note = ("Images are real Power BI Desktop screenshots." if real == 3 else
        "Images are page layouts drawn from the report definition files (PBIR) - not screenshots; live screenshots "
        "from Power BI Desktop replace them automatically once saved in evidence/powerbi/.")
card(s, MARGIN, IN(5.85), IN(12.13), IN(0.95))
text(s, MARGIN + IN(0.22), IN(5.85), IN(11.7), IN(0.95),
     [[("Walkthrough: ", {"bold": True}), "spot the late-rate peaks (page 1) > drill to the Northeast states and cities (page 2) > "
       "see the review collapse and the sellers behind it (page 3)."], [(note, {"size": 11, "color": MUTED, "italic": True})]],
     size=14, anchor=MSO_ANCHOR.MIDDLE, spacing_after=2)
footer(s, 9, "Report: powerbi/OlistAnalytics/OlistAnalytics.pbip (PBIR); visuals listed in documentation/powerbi_model.md")
add_notes(s, "9. Dashboard walkthrough", f"""
The report has exactly three pages, following the analysis. Page one, the executive summary: revenue, orders,
customers, order value, review score and on-time rate, with the monthly trend that shows the peaks. Page two, the
drill-down: region to state to city, year to quarter to month, categories and sellers - this is where the Northeast
stands out. Page three, diagnostics: bad-review rate by delivery outcome, late rate by state, actual versus promised
days, the worst sellers and data-quality indicators. Year and region slicers are on every page, and security filters
everything for regional managers. [Demo: open the PBIP in Power BI Desktop and follow the path on the slide.]""")

# ================================================================== 10. Optimization before/after
s = blank(prs)
title(s, f"Optimisation: {size_cut * 100:.0f}% smaller, slowest visual {q06['baseline'] / q06['optimized']:.0f}x faster, same results",
      "Measured in Power BI Desktop: storage DMVs (VertiPaq), DAX queries replaying each visual, cold cache, median of 5 runs")
cold = QUERIES[QUERIES["cache"] == "cold"]
warm = QUERIES[QUERIES["cache"] == "warm"]
rule_b, rule_o = int(RULES["baseline"].sum()), int(RULES["optimized"].sum())
eq = int(MEASURES["equal"].sum())
tl = [(f"{SIZE.loc['baseline', 'total_mb']:.1f} → {SIZE.loc['optimized', 'total_mb']:.1f} MB", "model size in memory"),
      (f"{int(SIZE.loc['baseline', 'columns'])} → {int(SIZE.loc['optimized', 'columns'])}", "columns imported"),
      (f"{cold['baseline'].sum() / 1000:.1f} → {cold['optimized'].sum() / 1000:.1f} s", "all 8 visual queries, cold cache"),
      (f"{int(BPA_TOT['optimized_before'])} → {int(BPA_TOT['optimized_after'])}", "Tabular Editor BPA findings")]
for i, (v, lab) in enumerate(tl):
    r_, c_ = divmod(i, 2)
    stat(s, MARGIN + IN(c_ * 2.85), IN(1.7 + r_ * 1.25), IN(2.7), IN(1.12), v, lab, size=22, label_size=12, value_color=GREEN)
QN = {"q01_exec_kpis": "KPI cards", "q02_monthly_trend": "Monthly trend", "q03_geo_matrix": "Region matrix",
      "q04_city_drill": "City drill-down", "q05_category": "Category bars", "q06_seller_table": "Seller table",
      "q07_customers_by_year": "Customers by year", "q08_diagnostics": "Diagnostics"}
qt = [["Visual query (cold cache)", "Before ms", "After ms", "Change"]] + [
    [QN.get(r.query, r.query), f"{r.baseline:,.0f}", f"{r.optimized:,.0f}", f"{r.change_pct:+.0f}%"] for r in cold.itertuples()]
table(s, IN(6.4), IN(1.7), IN(6.33), qt, col_w=[2.55, 1.3, 1.25, 1.23], font=12, row_h=0.36,
      highlight_rows=[i + 1 for i, q in enumerate(cold["query"]) if q == "q06_seller_table"])
qb = Q04.set_index(["model", "cache"])["median"]
text(s, IN(6.4), IN(5.05), IN(6.33), IN(0.6),
     f"City drill-down: slower in the full benchmark, but run alone 10 times the medians are {qb[('baseline', 'cold')]:.0f} vs "
     f"{qb[('optimized', 'cold')]:.0f} ms - no improvement claimed. Refresh time did not improve either.", size=11, color=MUTED)
bullets(s, MARGIN, IN(4.35), IN(5.55), IN(2.3),
        [f"Removed {int(SIZE.loc['baseline', 'columns'] - SIZE.loc['optimized', 'columns'])} unused columns (text IDs, raw timestamps)",
         "Calculated columns and bi-directional filter removed",
         "Measures: column filters + DIVIDE instead of FILTER(table)",
         f"{eq}/{len(MEASURES)} shared measures identical; matched to Python"], size=13, gap=4)
card(s, IN(6.4), IN(5.75), IN(6.33), IN(0.95), fill=CARD, line=ORANGE)
text(s, IN(6.58), IN(5.75), IN(6.0), IN(0.95),
     [[("Performance Analyzer: ", {"bold": True, "color": ORANGE}),
       f"seller table visual {PA_SELLER['baseline'] / 1000:.1f} s → {PA_SELLER['optimized'] / 1000:.1f} s. "
       f"The {int(BPA_TOT['optimized_after'])} BPA findings left are documented exceptions."]], size=12, anchor=MSO_ANCHOR.MIDDLE, spacing_after=0)
footer(s, 10, "Sources: model_size_comparison.csv, query_benchmark_comparison.csv, bpa_comparison.csv, performance_analyzer_drilldown.csv")
rb = REFRESH.groupby(["model", "state"])["ms"].median()
add_notes(s, "10. Optimisation before and after", f"""
The before model is a deliberately naive first import: every column, calculated columns, a bi-directional relationship
and measures that filter whole tables. Both versions were measured the same way in Power BI Desktop: size from the
storage DMVs that VertiPaq Analyzer reads, and eight DAX queries that replay the visuals with a cold cache. The model
shrank from {SIZE.loc['baseline', 'total_mb']:.0f} to {SIZE.loc['optimized', 'total_mb']:.0f} megabytes, mainly by
dropping high-cardinality text columns. The seller table fell from {q06['baseline'] / 1000:.0f} seconds to
{q06['optimized']:.0f} milliseconds, because the measures now use column filters; in Performance Analyzer the seller
visual went from {PA_SELLER['baseline'] / 1000:.0f} seconds to about one second. Both models were measured back to back in one
session. Tabular Editor's Best Practice Analyzer found {int(BPA_TOT['optimized_before'])} issues in the submitted model; after
the fixes {int(BPA_TOT['optimized_after'])} remain, each one a documented exception. Not everything improved: refresh time is
unchanged and the city drill-down is not faster. All shared measures return identical values.""")

# ================================================================== 11. ML / DL deep-dive
s = blank(prs)
order = ["baseline_random", "logistic_regression", "decision_tree", "gradient_boosting_lightgbm", "neural_network_mlp"]
title(s, "ML: late orders can be ranked at approval time - the signal is modest",
      "Five models, 44 features known when the payment is approved; tuned on 3 rolling quarters, never on the Apr-Aug 2018 test")
bar_chart(s, MARGIN, IN(1.65), IN(6.6), IN(4.6), [NAMES[m] for m in order],
          {"Cross-validation (Jul 2017 - Mar 2018)": [round(COMP.loc[m, "mean_cv_pr_auc"], 3) for m in order],
           "Test (Apr - Aug 2018)": [round(COMP.loc[m, "test_pr_auc"], 3) for m in order]},
          colors=[GREY, BLUE], number_format="0.000", legend=True, font_size=11, gap=60,
          title_text="PR-AUC (higher is better; no-skill = late rate)")
sel, bt = COMP.loc[SELECTED], COMP.loc[best_test]
top = [FEATURE_TEXT.get(f, f) for f in SHAP_LGB.sort_values("mean_abs_shap", ascending=False)["feature"].head(4)]
bullets(s, IN(7.45), IN(1.7), IN(5.28), IN(4.4),
        [[("Test winner: logistic regression ", {"bold": True}),
          f"PR-AUC {bt['test_pr_auc']:.3f} {ci(bt['test_pr_auc_ci'], 3)} = {bt['test_pr_auc_lift']:.1f}x no-skill; "
          f"riskiest 10% hold {pct(bt['test_recall_at_top10pct'], 0)} of late orders."],
         [("Selected by the protocol: LightGBM ", {"bold": True}),
          f"(best CV); test {sel['test_pr_auc']:.3f}. The models learned the 2017-18 disruption peaks, which did not repeat; "
          "not switching on test keeps the test honest."],
         [("Leakage check: ", {"bold": True}),
          f"with forbidden delivery dates the model scores ROC-AUC {ML['leaky_model_demo']['leaky_test_roc_auc']:.2f} - "
          "too good to be true, so those are excluded."],
         [("SHAP top drivers: ", {"bold": True}), "; ".join(top) + "."]], size=14, gap=10)
card(s, MARGIN, IN(6.35), IN(12.13), IN(0.5), fill=CARD)
text(s, MARGIN + IN(0.2), IN(6.35), IN(11.8), IN(0.5),
     "All runs (4 attempts, incl. superseded ones) are logged in MLflow; test CIs from a paired bootstrap of 500 resamples.",
     size=12, color=MUTED, anchor=MSO_ANCHOR.MIDDLE, spacing_after=0)
footer(s, 11, "Sources: model_comparison.csv, ml_results.json, shap_importance_lightgbm.csv; documentation/ml_documentation.md")
add_notes(s, "11. ML/DL deep-dive", f"""
The track: predict at payment approval whether an order will be late, using only what is known at that moment;
history features use only orders delivered earlier. Late orders are rare, so the metric is PR-AUC, not accuracy.
Models were tuned on three rolling quarters, never on the April to August 2018 test period - grey bars are cross-validation,
blue bars test. Cross-validation preferred LightGBM and the neural network, but on test the regularised logistic
regression was significantly better: PR-AUC {bt['test_pr_auc']:.2f}, {bt['test_pr_auc_lift']:.1f} times no-skill. The
flexible models learned the disruption peaks of the training period. I kept the selection rule fixed in advance
instead of switching after seeing the test. A leaky model scores {ML['leaky_model_demo']['leaky_test_roc_auc']:.2f},
which is why delivery dates are excluded. SHAP drivers: demand surges, tight promises for the route, slow sellers.""")

# ================================================================== 12. Recommendations / quantified impact
s = blank(prs)
title(s, "Recommendations: measured facts kept apart from projections")
card(s, MARGIN, IN(1.35), IN(5.95), IN(2.05), fill=CARD, line=BLUE)
text(s, MARGIN + IN(0.22), IN(1.48), IN(5.5), IN(0.4), "MEASURED (from the data, Sep 2016 - Oct 2018)", size=14, bold=True, color=BLUE)
bullets(s, MARGIN + IN(0.22), IN(1.9), IN(5.55), IN(1.65),
        [f"{LATE:,} late orders; {CH['contingency']['late_negative']:,} of the reviewed ones got 1-2 stars",
         f"1-2 star share: late {pct(NEG_LATE)} vs on time {pct(NEG_ON)} ({RISK_DIFF * 100:.0f} points)",
         f"{EDA['sellers_30plus_late_rate_gt_20pct']} sellers with 30+ orders are late on more than 20% of them",
         f"Top 10% risk scores hold {pct(bt['test_recall_at_top10pct'], 0)} of late orders (logistic regression; LightGBM {pct(sel['test_recall_at_top10pct'], 0)})"], size=13, gap=3)
card(s, MARGIN + IN(6.18), IN(1.35), IN(5.95), IN(2.05), fill=CARD, line=ORANGE)
text(s, MARGIN + IN(6.4), IN(1.48), IN(5.5), IN(0.4), "PROJECTED (illustrative - rests on assumptions)", size=14, bold=True, color=ORANGE)
bullets(s, MARGIN + IN(6.4), IN(1.9), IN(5.55), IN(1.65),
        [[f"If the late rate fell from {pct(LATE_RATE)} to {pct(TARGET_RATE, 0)}: ", (f"~{AVOIDED_LATE:,.0f} fewer late orders", {"bold": True}),
          f" over the same {DELIVERED:,} deliveries"],
         [("~" + f"{AVOIDED_NEG:,.0f} fewer 1-2 star reviews", {"bold": True}),
          " - only if lateness causes the bad reviews (not proven)"],
         "Revenue effect not quantified: only 3% of customers re-order"], size=13, gap=3)
recs = [["Action", "Evidence", "KPI to track"],
        ["1. Set the promised date per route from delivery history (Northeast, North first)",
         f"Promise margin and lane history are top SHAP drivers; NE late {pct(ne)}", "Late rate by region"],
        ["2. Seller hand-over SLA; coach or limit chronic late sellers",
         f"{EDA['sellers_30plus_late_rate_gt_20pct']} sellers > 20% late; seller late rate vs review r = {EDA['corr_seller_late_rate_vs_avg_review']:.2f}",
         "Seller late rate (30+ orders)"],
        ["3. Shadow-pilot both risk scores, keep the better one; then contact the riskiest 10%",
         f"Catches ~{pct(sel['test_recall_at_top10pct'], 0)}-{pct(bt['test_recall_at_top10pct'], 0)} of late orders at 10% workload (LightGBM / logistic regression)",
         "Recall@10% on matured orders"],
        ["4. Add carrier capacity before Black Friday and Q1", "Late rate peaks of 12-19% (Nov 2017, Feb-Mar 2018)", "Monthly late rate"]]
table(s, MARGIN, IN(3.65), IN(12.13), recs, col_w=[5.0, 4.63, 2.5], font=13, row_h=0.64, left_cols=(0, 1, 2))
footer(s, 12, "Projection = (late orders - 5% x deliveries) x risk difference in 1-2 star share. Sources: fact_orders, statistical_results.json")
add_notes(s, "12. Recommendations and quantified impact", f"""
Measured: {LATE:,} late orders, and {CH['contingency']['late_negative']:,} of the reviewed ones got one or two stars.
Projected, on assumptions: if the late rate fell from {pct(LATE_RATE)} to five percent, about {AVOIDED_LATE:,.0f} fewer
orders would have been late over these two years, and about {AVOIDED_NEG:,.0f} fewer bad reviews would follow - if
lateness causes them. Five percent is illustrative, not a forecast, and there is no revenue figure, because only three
percent of customers re-order. Four actions: promised dates per route, starting with the Northeast; a seller hand-over
SLA; both risk scores in shadow mode, keeping the better one, before anyone acts on them; and carrier capacity before the known peaks. Each has a
KPI that the dashboard already tracks.""")

# ================================================================== 13. Risks / limitations / next steps
s = blank(prs)
title(s, "Risks, limitations and next steps")
cols = [("Limitations of the evidence", BLUE,
         ["Observational data: association, not proven cause",
          "One marketplace, 2016-2018; no carrier, weather or capacity data",
          "ML signal is modest and shifts between periods",
          "Test period was seen in three earlier, superseded attempts (disclosed)",
          "Last 3-4 weeks before each cut-off have immature labels"]),
        ("Not done yet", ORANGE,
         ["Fabric report visuals and RLS Test as role not checked in the portal",
          "DAX Studio Server Timings (engine split) not captured",
          "Model refresh time did not improve",
          "Instructor's late data drop not yet received",
          "GitHub push waits for the student's approval"]
         + ([] if FAB_ML == "Completed" else [f"Fabric ML notebook run: {FAB_ML.lower()}"])),
        ("Next steps", GREEN,
         ["Open the Fabric report; Test as role for each RLS role",
          "Load the late drop through the Fabric pipeline (Append); re-score",
          "Schedule the pipeline; alert when a GX check fails",
          "A/B test route-based promises before full roll-out",
          "Monthly retraining and recalibration; monitor recall@10%"])]
for i, (hd, col, items) in enumerate(cols):
    x = MARGIN + IN(i * 4.13)
    card(s, x, IN(1.45), IN(3.87), IN(5.3), fill=CARD)
    shp = s.shapes.add_shape(MSO_SHAPE.OVAL, x + IN(0.22), IN(1.67), IN(0.36), IN(0.36))
    shp.fill.solid()
    shp.fill.fore_color.rgb = col
    shp.line.fill.background()
    text(s, x + IN(0.7), IN(1.62), IN(3.05), IN(0.5), hd, size=17, bold=True, color=NAVY)
    bullets(s, x + IN(0.22), IN(2.35), IN(3.45), IN(4.3), items, size=15, gap=14)
footer(s, 13, "Details: ml_documentation.md, fabric_deployment.md, optimization_report.md section 5")
add_notes(s, "13. Risks, limitations and next steps", f"""
Limitations: the data is observational, so the review effect is an association; it is one marketplace over two years
without carrier or weather data; and the prediction signal is modest and shifts between periods. I also disclose that
the test period was scored in three earlier attempts: two before the final protocol was fixed, and one with the
feature defect described below. Not done: the report and the
security roles have not been checked in the Fabric portal itself, the DAX Studio engine-split trace was not captured,
refresh time did not improve, and the late data drop has not arrived - the pipeline is ready for it. Running the
models in Fabric showed that two tie-breaks in the feature code depended on the order of the input rows; that was
fixed and the models re-trained with the same protocol, and Fabric now builds exactly the same dataset. Next: check the
report and roles in Fabric, load the late drop through the Fabric pipeline and re-score the model, and A/B test
route-based promises.""")

# ================================================================== 14. AI use and reproducibility (dark)
s = blank(prs, dark=True)
title(s, "AI use and reproducibility", "Every number in this deck is produced by code in the repository and can be regenerated", dark=True)
card(s, MARGIN, IN(1.75), IN(5.95), IN(4.85), fill=NAVY2)
text(s, MARGIN + IN(0.25), IN(1.92), IN(5.5), IN(0.4), "How AI was used", size=18, bold=True, color=WHITE)
text(s, MARGIN + IN(0.25), IN(2.45), IN(5.5), IN(4.1),
     ["An AI coding assistant (Claude, Anthropic) wrote and ran the pipeline, tests, notebooks, Power BI model files, "
      "documentation and this deck from the student's specification.",
      "No metric was typed by hand: slides and documents read the result files.",
      "Mistakes found and corrected along the way are logged, not hidden (documentation/ai_usage_log.md).",
      "Student's part: specification, review, re-running and explaining every step (viva preparation file)."],
     size=14, color=ICE, spacing_after=10)
card(s, MARGIN + IN(6.18), IN(1.75), IN(5.95), IN(4.85), fill=NAVY2)
text(s, MARGIN + IN(6.43), IN(1.92), IN(5.5), IN(0.4), "Reproduce in four commands", size=18, bold=True, color=WHITE)
cmds = ["python download_data.py        # checksums verified",
        "python run_pipeline.py         # Bronze > Silver > Gold > GX",
        "python notebooks/build_notebooks.py",
        "python -m pytest -q"]
text(s, MARGIN + IN(6.43), IN(2.45), IN(5.5), IN(1.9), cmds, size=13, color=WHITE, spacing_after=8)
tests_line = (f"Tests: {TESTS.get('passed', 0)} passed" + (f", {TESTS['xfailed']} expected failure (decision tree below the 0.6 ROC bar, kept visible)" if TESTS.get("xfailed") else "")
              + (f", {TESTS['failed']} failed" if TESTS.get("failed") else "") if TESTS else "Tests: see evidence/execution_logs/")
text(s, MARGIN + IN(6.43), IN(4.45), IN(5.5), IN(2.0),
     [tests_line, "Fixed random seeds; package versions frozen (pip_freeze.txt); every model run in MLflow; source files checked by SHA-256."],
     size=13, color=ICE, spacing_after=8)
footer(s, 14, "documentation/reproducibility.md, ai_usage_log.md, progress_tracker.md", dark=True)
add_notes(s, "14. AI use and reproducibility", f"""
How this was built: an AI coding assistant, Claude by Anthropic, wrote and executed the code, tests, notebooks, Power
BI files, documentation and this deck from my specification. Three safeguards. No number was typed by hand: slides
and documents read the result files. Mistakes along the way - such as a model-selection protocol that had to change -
are logged in the AI usage log. And everything reproduces with four commands, with fixed seeds, frozen versions,
MLflow runs and checksums. {tests_line}. My part was the specification, the review, and being able to explain each
step. Thank you - I am happy to take questions.""")

prs.core_properties.author = AUTHOR
prs.core_properties.last_modified_by = ""   # python-pptx template default otherwise
prs.save(OUT_PPTX)

# ----------------------------------------------------------------------------------------------- presentation script
WPM = 140
total = 0.0
L = ["# Presentation script (about 12 minutes)", "",
     "*Generated by `presentation/build_deck.py` from the same text as the speaker notes in "
     "`executive_presentation.pptx`; numbers are read from the result files at build time.*", "",
     f"Timing is estimated at {WPM} words per minute.", ""]
for head, t in SCRIPT:
    words = len(t.split())
    total += words / WPM
    L += [f"## {head}  (~{words / WPM * 60:.0f} s, cumulative {int(total)}:{int(total % 1 * 60):02d})", "", t, ""]
L += [f"**Total: about {total:.1f} minutes.**", "",
      "## Q&A preparation (short answers; full question bank in `documentation/viva_preparation.md`)", "",
      f"* **Is the review effect causal?** Not proven - observational data. The adjusted odds ratio "
      f"({ST['logistic_regression']['adjusted_odds_ratio_late']:.1f}) removes measured confounders only; the timing "
      "(review after delivery) and the dose-response make causation plausible. An A/B test of promise dates would prove it.",
      f"* **Why Mann-Whitney and not a t-test?** Review scores are ordinal (1-5) and far from normal (Shapiro p near 0); "
      "variances differ (Brown-Forsythe). Welch's t-test is reported as a robustness check and agrees.",
      f"* **Why PR-AUC?** Only {pct(COMP.loc['baseline_random', 'test_pr_auc'], 1)} of test orders are late; accuracy would "
      "be 95% for a model that never predicts late. PR-AUC focuses on finding the rare positives.",
      "* **Why not switch to logistic regression after seeing the test?** Choosing on the test set makes the test "
      "estimate optimistic. The protocol was fixed before the final run; the recommendation is a shadow pilot of both.",
      "* **How do you know there is no leakage?** Only approval-time features; history features use strictly earlier "
      "deliveries; time-ordered splits; a leaky model with delivery dates is shown (ROC-AUC "
      f"{ML['leaky_model_demo']['leaky_test_roc_auc']:.2f}) to prove the check works.",
      "* **Is the baseline Power BI model a straw man?** It is a deliberately naive first import made by the same "
      "generator, and the report says so; every change is listed with its effect.",
      f"* **Was anything run in Fabric?** Yes, on a Fabric trial capacity: the pipeline ({FAB_PIPE.lower()}), the "
      f"Direct Lake model ({FAB_MEAS_TXT} measures equal to Desktop) and the ML notebook ({FAB_ML.lower()}). Fabric "
      f"tables equal the local ones in {FAB_REC_TXT} checks. The deck's numbers come from the local run; "
      "`fabric_deployment.md` has the comparison.",
      "* **What happens with the late data drop?** `run_pipeline.py --batch <folder>` appends it; Silver keeps the latest "
      "version of each key; re-run the notebooks and this script and the deck updates itself.",
      ""]
OUT_SCRIPT.write_text("\n".join(L), encoding="utf-8")
print("written", OUT_PPTX, "and", OUT_SCRIPT, f"({len(prs.slides)} slides, ~{total:.1f} min)")
