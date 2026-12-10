"""Builds and executes the 13 project notebooks (outputs are kept in the .ipynb files as evidence).

    .venv/Scripts/python notebooks/build_notebooks.py            # build + execute all
    .venv/Scripts/python notebooks/build_notebooks.py --only 07  # one notebook

Each notebook imports the tested package in src/olist, so notebook results and unit-tested code are identical.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import nbformat as nbf
from nbconvert.preprocessors import ExecutePreprocessor

NB_DIR = Path(__file__).resolve().parent
SETUP = """import sys, os
from pathlib import Path
ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)
import pandas as pd
pd.set_option("display.max_columns", 50); pd.set_option("display.width", 200)
from IPython.display import Image, Markdown, display"""


def md(s):
    return nbf.v4.new_markdown_cell(s.strip())


def code(s):
    return nbf.v4.new_code_cell(s.strip())


NOTEBOOKS: dict[str, tuple[str, list]] = {}

NOTEBOOKS["01_data_ingestion"] = ("Stage 1 - Bronze ingestion", [
    md("""# 01 - Data ingestion (Bronze)
**Goal:** load the nine Olist CSV files, unchanged, into Bronze Delta tables with lineage columns and an ingestion report.

* In Microsoft Fabric this is done by the Data Factory pipeline `pl_ingest_olist_bronze` (metadata-driven ForEach + Copy
  activity into Lakehouse tables, see `fabric/pipelines`).  This notebook runs the **local equivalent** (`src/olist/ingestion.py`)
  which writes the same Delta format.
* Bronze keeps every value as **raw text** (typing happens in Silver) and adds `_batch_id`, `_source_file`, `_source_row`,
  `_ingested_at`.
* Each file is checked against a **source contract** (expected column list).  Missing columns fail the file; extra columns
  are accepted as schema drift and reported."""),
    code(SETUP),
    md("## Source files"),
    code("""from olist.config import RAW_DIR, SOURCE_FILES
files = pd.DataFrame([{"table": t, "file": s["file"], "size_MB": round((RAW_DIR / s["file"]).stat().st_size / 1e6, 2),
                       "contract_columns": len(s["columns"])} for t, s in SOURCE_FILES.items()])
print(len(files), "source files in the contract")
files"""),
    md("## Run the ingestion (initial full load)"),
    code("""from olist.ingestion import run_ingestion
report = run_ingestion(RAW_DIR, batch_id="initial_load", mode="overwrite")
report[["table", "source_file", "file_size_bytes", "source_record_count", "row_count", "column_count",
        "bronze_rows_for_batch", "status", "started_at"]]"""),
    md("## Verification\nEvery file must be `SUCCEEDED` and the Bronze row count must equal an *independent* csv-module record count "
       "(which correctly handles review comments that contain line breaks)."),
    code("""assert (report["status"].isin(["SUCCEEDED", "SUCCEEDED_WITH_WARNINGS"])).all()
assert (report["bronze_rows_for_batch"] == report["source_record_count"]).all()
print("All", len(report), "files ingested; total rows:", f"{int(report['row_count'].sum()):,}")"""),
    code("""from olist.utils import read_delta
from olist.config import BRONZE_DIR
read_delta(BRONZE_DIR / "orders").head(3)"""),
])

NOTEBOOKS["02_data_profiling"] = ("Stage 2A - Profiling", [
    md("""# 02 - Data profiling
Column statistics, duplicates, referential integrity, date-sequence consistency and domain checks on Bronze.
Findings here drive the cleaning rules in notebook 03."""),
    code(SETUP),
    code("""from olist.profiling import run_profiling
prof = run_profiling()
prof["duplicates"]"""),
    md("## Order status mix"), code("prof['status']"),
    md("## Referential integrity (child -> parent coverage)"), code("prof['referential_integrity']"),
    md("## Date-sequence consistency"), code("prof['date_consistency']"),
    md("## Domain / validity checks"), code("prof['domain']"),
    md("## Payments vs items reconciliation"), code("prof['payments_vs_items']"),
    md("## Column profile (first 40 rows; full table in reports/data_quality/profiling_columns.csv)"),
    code("prof['columns'].drop(columns=['example']).head(40)"),
])

NOTEBOOKS["03_data_cleaning"] = ("Stage 2C - Silver", [
    md("""# 03 - Data cleaning (Silver)
Rules (all in `src/olist/cleaning.py`, mirrored in `fabric/notebooks/nb_02_silver_cleaning.py`):

| Problem found in profiling | Treatment in Silver |
|---|---|
| Zip prefixes must stay 5-character text (a numeric load would drop leading zeros; 0 such rows found in this extract) | kept as text, zero-padded defensively |
| City names with accents / inconsistent spacing | lower-case, strip accents, collapse spaces |
| Exact duplicate geolocation points | removed (no information lost) |
| Timestamps stored as text | parsed with an explicit format |
| Source column typos `product_name_lenght` | renamed to `product_name_length` |
| Two categories missing from translation file | documented manual English mapping |
| Orders with several reviews | all kept; latest flagged `is_latest_review_for_order` |
| Impossible date sequences, missing delivery dates, zero installments | **kept and flagged** with `dq_*` columns |
| Same key in several batches (late data drop) | latest batch wins |

Values are never invented: missing product categories remain missing (they become *unknown* in the Gold dimension)."""),
    code(SETUP),
    code("""from olist.cleaning import run_cleaning
silver = run_cleaning()
pd.DataFrame([{"table": k, "rows": len(v), "columns": v.shape[1]} for k, v in silver.items()])"""),
    md("## Before / after examples"),
    code("""from olist.utils import read_delta
from olist.config import BRONZE_DIR
b = read_delta(BRONZE_DIR / "customers")
print("Bronze zip examples:", b["customer_zip_code_prefix"].str.len().value_counts().to_dict())
print("Silver zip lengths:", silver["customers"]["customer_zip_code_prefix"].str.len().value_counts().to_dict())
g = read_delta(BRONZE_DIR / "geolocation")
print(f"Geolocation rows Bronze {len(g):,} -> Silver {len(silver['geolocation']):,}")"""),
    code("""flags = {c: int(silver["orders"][c].sum()) for c in silver["orders"].columns if c.startswith("dq_")}
flags |= {f"products.{c}": int(silver["products"][c].sum()) for c in silver["products"].columns if c.startswith("dq_")}
flags |= {f"payments.{c}": int(silver["order_payments"][c].sum()) for c in silver["order_payments"].columns if c.startswith("dq_")}
pd.Series(flags, name="flagged_rows")"""),
    code("""r = silver["order_reviews"]
print("orders with >1 review:", int((r.groupby('order_id').size() > 1).sum()))
print("latest-review flag per order is unique:", bool((r.groupby('order_id')['is_latest_review_for_order'].sum() == 1).all()))"""),
])

NOTEBOOKS["04_data_quality"] = ("Stage 2B - Great Expectations", [
    md("""# 04 - Data quality validation (Great Expectations)
GX Core 1.x suites for every Silver table and the Gold star schema, run through checkpoints that also build GX Data Docs
(copied to `evidence/data_quality/gx_data_docs`).  Referential-integrity rules are validated on boolean helper columns
(`_ri_*`, `_fk_*`) so that the suites stay small."""),
    code(SETUP),
    code("""from olist.cleaning import load_silver
from olist.config import GOLD_DIR
from olist.utils import read_delta
from olist.quality import run_quality
silver = {n: load_silver(n) for n in ["customers", "sellers", "geolocation", "zip_centroids", "orders", "order_items",
                                      "order_payments", "order_reviews", "products", "category_translation"]}
gold = {n: read_delta(GOLD_DIR / n) for n in ["dim_date", "dim_customer", "dim_seller", "dim_product", "fact_orders",
                                             "fact_order_items"]}
res = run_quality(silver, gold)
res.groupby(["layer", "suite"])["success"].agg(expectations="size", passed="sum")"""),
    md("## Failed expectations (genuine data-quality findings, documented in documentation/data_quality_report.md)"),
    code("""res[~res["success"]][["suite", "expectation", "column", "element_count", "unexpected_count", "unexpected_percent"]]"""),
])

NOTEBOOKS["05_star_schema"] = ("Stage 2D - Gold", [
    md("""# 05 - Star schema (Gold)
**Grain**
* `fact_order_items` - one row per order line (`order_id`, `order_item_id`): price, freight, product, seller.
* `fact_orders` - one row per order: payment value, delivery timing, late flag, review score.  These are order-level facts;
  storing them on lines would double count them for multi-item orders.

Dimensions: `dim_customer`, `dim_seller`, `dim_product`, `dim_date` (+ `security_user_region` for dynamic RLS).
Surrogate integer keys; natural keys retained as attributes; unknown members (key -1) guarantee referential integrity."""),
    code(SETUP),
    code("""from olist.gold import run_gold
gold = run_gold()
pd.DataFrame([{"table": k, "rows": len(v), "columns": v.shape[1]} for k, v in gold.items()])"""),
    md("## Grain and integrity checks"),
    code("""fi, fo = gold["fact_order_items"], gold["fact_orders"]
checks = {
  "fact_order_items unique (order_id, order_item_id)": not fi.duplicated(["order_id", "order_item_id"]).any(),
  "fact_orders unique order_id": fo["order_id"].is_unique,
  "items -> dim_customer": fi["customer_key"].isin(gold["dim_customer"]["customer_key"]).all(),
  "items -> dim_seller": fi["seller_key"].isin(gold["dim_seller"]["seller_key"]).all(),
  "items -> dim_product": fi["product_key"].isin(gold["dim_product"]["product_key"]).all(),
  "items -> dim_date": fi["purchase_date_key"].isin(gold["dim_date"]["date_key"]).all(),
  "orders -> dim_customer": fo["customer_key"].isin(gold["dim_customer"]["customer_key"]).all(),
  "no fact row mapped to Unknown member": bool((fi[["customer_key", "seller_key", "product_key"]] > 0).all().all()),
  "order items_value == sum of its lines": bool(abs(fo["items_value"].sum() - fi["price"].sum()) < 0.01),
}
pd.Series(checks, name="passed")"""),
    md("## Star schema diagram"),
    code("""from olist.diagrams import star_schema_diagram
p = star_schema_diagram()
Image(filename=str(p))"""),
])

NOTEBOOKS["06_exploratory_analysis"] = ("Stage 4A - EDA", [
    md("# 06 - Exploratory data analysis\nComputed from the Gold star schema.  Figures are saved to `artifacts/plots/eda`."),
    code(SETUP),
    code("""from olist.eda import run_eda
s = run_eda()
pd.Series(s["kpis"])"""),
    code("""import glob
for f in sorted(glob.glob("artifacts/plots/eda/*.png")):
    display(Markdown(f"**{Path(f).stem}**")); display(Image(filename=f))"""),
    code("""pd.DataFrame(s["region"])"""),
    code("""{k: s[k] for k in ["repeat_customer_rate", "sellers_for_80pct_revenue", "sellers_total", "top10pct_sellers_revenue_share",
                    "yoy_growth_jan_aug", "peak_month", "busiest_weekday", "corr_seller_late_rate_vs_avg_review",
                    "top5_category_revenue_share", "payment_mix"]}"""),
])

NOTEBOOKS["07_statistical_testing"] = ("Stage 4B - Statistics", [
    md("""# 07 - Statistical testing
**Business problem.** Olist promises customers a delivery date. If missed promises damage satisfaction, logistics
investment is justified by retention/reputation, not only by cost.

**Research question.** Is late delivery associated with lower customer review scores?

* **H0:** review-score distributions are identical for late and on-time delivered orders.
* **H1:** they differ (two-sided).  alpha = 0.05.
* **Variables:** `is_late` (binary: delivered on a calendar day after the promised date) and `review_score` (ordinal 1-5,
  latest review per order).  Unit = delivered order with a review.
* **Test choice:** review score is ordinal and far from normal -> **Mann-Whitney U** (primary) with Cliff's delta /
  rank-biserial effect size.  Secondary: chi-square test of independence on late x negative review (1-2 stars) with
  risk ratio and 95% CI.  Robustness: Welch t-test on means, Spearman dose-response, multivariable logistic regression
  and an ordered logit controlling for observable confounders."""),
    code(SETUP),
    code("""from olist.stats_analysis import run_stats
r = run_stats()
pd.DataFrame(r["descriptives"]).T"""),
    md("## Assumption checks"), code("r['assumptions']"),
    md("## Primary test - Mann-Whitney U"), code("r['mann_whitney']"),
    md("## Mean difference (Welch) and effect size"), code("r['welch_t']"),
    md("## Secondary test - chi-square on negative reviews"), code("r['chi_square']"),
    md("## Dose-response"), code("r['dose_response']"),
    md("## Confounder-adjusted models"), code("r['logistic_regression']"), code("r['ordered_logit']"),
    md("## Decision and interpretation"), code("print(r['decision']); print(r['interpretation'])"),
    code("""display(Image(filename="artifacts/plots/stats/mean_review_late_vs_ontime.png"))
display(Image(filename="artifacts/plots/stats/negative_review_share.png"))"""),
    md("""**Association vs causation.** The design is observational: late orders may differ systematically (remote regions,
heavy items, multi-seller baskets).  Controlling for observable confounders leaves a large association, but unobserved
factors (e.g. product defects that also delay shipping) cannot be ruled out.  A causal claim would need an experiment
(e.g. randomised delivery-promise buffers) or quasi-experimental design."""),
])

NOTEBOOKS["08_feature_engineering"] = ("Track 5 - Features", [
    md("""# 08 - Feature engineering and leakage audit
**Problem selected: late-delivery prediction** (classification).  Feasibility check: every order carries a promised
date at purchase time and the actual delivery date afterwards, so the target is well-defined for ~96k delivered orders,
and plenty of information exists at the moment the order is approved.  It is also the problem with the most direct
business lever: the statistical analysis (notebook 07) shows late deliveries are strongly associated with bad reviews.

**Prediction time = order approval.**  Only information available at that moment may be used."""),
    code(SETUP),
    code("""from olist.features import build_ml_dataset, LEAKAGE_AUDIT, FEATURES, NUMERIC_FEATURES, CATEGORICAL_FEATURES, TARGET
ds = build_ml_dataset()
print(ds.shape, "late rate", round(ds[TARGET].mean(), 4))
ds[FEATURES].describe(include="all").T.head(45)"""),
    md("## Leakage audit"),
    code("""pd.DataFrame(LEAKAGE_AUDIT, columns=["column / practice", "why it leaks", "action"])"""),
    md("## Point-in-time historical features\nSeller, lane (seller state -> customer state) and customer-state late rates only count "
       "orders that had been **delivered before** the current order was purchased (unit-tested in tests/test_features.py)."),
    code("""ds[["purchase_ts", "seller_prior_deliveries", "seller_prior_late_rate", "lane_prior_late_rate", "orders_last_7d"]].tail(5)"""),
])

for nb, title, fn, desc in [
    ("09_baseline_models", "Baselines", "train_baselines",
     "No-skill reference (random scores), **logistic regression** (scaled numerics + one-hot categoricals, balanced class "
     "weights) and a **decision tree** (depth/leaf size tuned on validation PR-AUC)."),
    ("10_gradient_boosting", "Gradient boosting", "train_gbm",
     "**LightGBM** with native categorical handling, small grid over `num_leaves` x `min_child_samples`, early stopping on "
     "validation average precision."),
    ("11_neural_network", "Neural network", "train_nn",
     "Feed-forward **neural network** (PyTorch MLP 128-64, BatchNorm, ReLU, Dropout 0.2, AdamW, BCE loss with positive-class "
     "weight, early stopping on validation PR-AUC) on the same preprocessed features as the logistic regression."),
]:
    NOTEBOOKS[nb] = (f"Track 5 - {title}", [
        md(f"""# {nb[:2]} - {title}
{desc}

Chronological split: **train** = purchases before 2018-01-01, **valid** = Jan-Mar 2018 (tuning + threshold),
**test** = Apr-Aug 2018 (reported only).  Every run is logged to MLflow (`artifacts/experiment_tracking`)."""),
        code(SETUP),
        code("""from olist import ml
ctx = ml.prepare()
ctx.split_info"""),
        code(f"""res = ml.{fn}(ctx)
pd.DataFrame({{n: {{**{{"valid_" + k: v for k, v in r["valid"].items() if k in ("pr_auc", "roc_auc")}},
                   **{{"test_" + k: v for k, v in r["test"].items() if k in ("pr_auc", "roc_auc", "precision", "recall", "f1")}},
                   "threshold": r["threshold"]}} for n, r in res.items()}}).T"""),
        code("""{n: r["params"] for n, r in res.items()}"""),
    ])
NOTEBOOKS["11_neural_network"][1].append(code("""display(Image(filename="artifacts/plots/ml/nn_training_curve.png"))"""))

NOTEBOOKS["12_model_evaluation"] = ("Track 5 - Evaluation", [
    md("""# 12 - Model evaluation and comparison
Same chronological split and metrics for every model.  Classes are imbalanced (~8% late), so models are **selected on
validation PR-AUC**, not accuracy; the decision threshold is the F1-optimal threshold on validation, applied unchanged to
test.  `recall_at_top10pct` answers the operational question: *if the operations team reviews the 10% riskiest orders,
what share of all late orders do they catch?*"""),
    code(SETUP),
    code("""from olist import ml
ctx = ml.prepare()
out = ml.compare_models(ctx)
out["comparison"]"""),
    code("""display(Image(filename="artifacts/plots/ml/roc_pr_curves_test.png"))
display(Image(filename="artifacts/plots/ml/confusion_matrix_best.png"))
display(Image(filename="artifacts/plots/ml/risk_deciles_best.png"))"""),
    md("## Leakage demonstration\nThe same LightGBM trained *with* actual carrier/delivery dates scores far higher - which is "
       "exactly why those columns are excluded: they are not known when the prediction is needed."),
    code("out['leaky']"),
])

NOTEBOOKS["13_shap_explainability"] = ("Track 5 - SHAP", [
    md("""# 13 - SHAP explainability
* **Global**: mean |SHAP| ranking and beeswarm for LightGBM (TreeExplainer, exact for trees).
* **Feature influence**: dependence plots for the strongest numeric drivers.
* **Individual**: waterfall explanations for the highest- and lowest-risk orders in the sample.
* **Cross-check**: GradientExplainer on the neural network - do both models rely on the same drivers?"""),
    code(SETUP),
    code("""from olist import ml
ctx = ml.prepare()
s = ml.run_shap(ctx)
pd.DataFrame(s["lightgbm_top15"])"""),
    code("""print("SHAP additivity max error (log-odds):", s["additivity_max_abs_error"])
for f in ["shap_bar_lightgbm", "shap_beeswarm_lightgbm", "shap_waterfall_high_risk", "shap_waterfall_low_risk", "shap_bar_mlp"]:
    p = Path(f"artifacts/plots/ml/{f}.png")
    if p.exists():
        display(Markdown(f"**{f}**")); display(Image(filename=str(p)))"""),
    code("""import glob
for f in sorted(glob.glob("artifacts/plots/ml/shap_dependence_*.png")):
    display(Image(filename=f))"""),
    code("""s["individual"]"""),
    code("""s["top10_agreement_lgbm_vs_mlp"]"""),
])


def build(only: str | None = None, execute: bool = True, timeout: int = 3600) -> list[dict]:
    log = []
    for name, (title, cells) in NOTEBOOKS.items():
        if only and not name.startswith(only):
            continue
        nb = nbf.v4.new_notebook()
        nb.metadata["kernelspec"] = {"name": "olist-venv", "display_name": "Python 3.11 (olist venv)", "language": "python"}
        nb.cells = cells
        path = NB_DIR / f"{name}.ipynb"
        t = time.perf_counter()
        status = "built"
        if execute:
            ep = ExecutePreprocessor(timeout=timeout, kernel_name="olist-venv")
            try:
                ep.preprocess(nb, {"metadata": {"path": str(NB_DIR)}})
                status = "executed"
            except Exception as exc:  # keep the partially executed notebook for debugging
                status = f"FAILED: {type(exc).__name__}"
                print(name, "failed:", str(exc)[-1500:])
        nbf.write(nb, path)
        log.append({"notebook": name, "status": status, "seconds": round(time.perf_counter() - t, 1)})
        print(log[-1], flush=True)
    return log


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--no-exec", action="store_true")
    a = ap.parse_args()
    res = build(a.only, not a.no_exec)
    sys.path.insert(0, str(NB_DIR.parent / "src"))
    from olist.utils import write_json
    from olist.config import EVIDENCE_DIR
    write_json(res, EVIDENCE_DIR / "execution_logs" / f"notebook_run{'_' + a.only if a.only else ''}.json")
    if any(r["status"].startswith("FAILED") for r in res):
        raise SystemExit(1)
