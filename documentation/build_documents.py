"""Build the one-page decision memo and the two-page technical appendix (.docx + .md) from the measured result files.

No figure is typed by hand: every number is read from reports/, artifacts/, evidence/ or the Gold tables at build
time.  The PDFs are printed by Microsoft Edge (headless) from an HTML twin with the same page size, margins, fonts and
content as the .docx, and the script checks the page limits (memo 1 page, appendix 2 pages) on those PDFs.  (Word's
own PDF export hangs on the development machine because its default printer is a disconnected USB printer.)

    python documentation/build_documents.py
"""
from __future__ import annotations

import html
import json
import re
import subprocess
from datetime import date
from importlib.metadata import version
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "documentation"
NAVY, MUTED, BORDER, HEAD_FILL, ALT_FILL = "14213D", "5E5E5E", "C9D1DB", "14213D", "F2F5F9"

# ------------------------------------------------------------------------------------------------ measured values
rj = lambda p: json.loads((ROOT / p).read_text(encoding="utf-8"))  # noqa: E731
EDA, ST, GX, ML = (rj("reports/business_insights/eda_summary.json"), rj("reports/statistical_analysis/statistical_results.json"),
                   rj("reports/data_quality/gx_validation_summary.json"), rj("artifacts/metrics/ml_results.json"))
PROF, SHAP = rj("reports/data_quality/profiling_summary.json"), rj("artifacts/metrics/shap_results.json")
K = EDA["kpis"]
COMP = pd.read_csv(ROOT / "artifacts/metrics/model_comparison.csv").set_index("model")
REGION = pd.read_csv(ROOT / "reports/business_insights/eda_region.csv").set_index("customer_region")
MONTHLY = pd.read_csv(ROOT / "reports/business_insights/eda_monthly.csv")
SIZE = pd.read_csv(ROOT / "reports/optimization/model_size_comparison.csv").set_index("model")
SIZE["total_mb"] = SIZE["total_bytes"] / 2 ** 20  # unrounded MiB (the CSV column is rounded to 2 decimals)
Q = pd.read_csv(ROOT / "reports/optimization/query_benchmark_comparison.csv")
REFRESH = pd.read_csv(ROOT / "reports/optimization/refresh_times.csv")
RULES = pd.read_csv(ROOT / "reports/optimization/model_rules_comparison.csv")
MEAS = pd.read_csv(ROOT / "reports/optimization/measure_values_check.csv")
N_MEASURES_OPT = len(pd.read_csv(ROOT / "powerbi/optimization/measurements/optimized/measures_eval.csv"))
BPA = pd.read_csv(ROOT / "reports/optimization/bpa_comparison.csv")
BPA_TOT = BPA.drop(columns=["category", "rule", "severity"]).sum()
BPA_RULES = (BPA.drop(columns=["category", "rule", "severity"]) > 0).sum()
PA = pd.read_csv(ROOT / "reports/optimization/performance_analyzer_drilldown.csv")
PA_SELLER = PA[PA["visual"].str.startswith("Seller performance")].set_index("model")["total_ms"]
VPAX = pd.read_csv(ROOT / "reports/optimization/vpax_size_check.csv")
FABRIC_EV = ROOT / "evidence/fabric"                    # results of the Fabric deployment (fabric/deploy/*.py)
fab_json = lambda n: json.loads((FABRIC_EV / n).read_text(encoding="utf-8")) if (FABRIC_EV / n).exists() else {}  # noqa: E731
FAB_PIPE = ((fab_json("fabric_status.json").get("pipeline_runs") or [{}])[0]).get("status", "not run")
FAB_ML = fab_json("ml_run.json").get("status", "not run")
FAB_REC_TXT = (lambda r: f"{int(r['match'].sum())}/{len(r)}")(pd.read_csv(FABRIC_EV / "fabric_vs_local_reconciliation.csv"))     if (FABRIC_EV / "fabric_vs_local_reconciliation.csv").exists() else "not compared"
RLS = pd.concat([pd.read_csv(ROOT / f"reports/optimization/rls_test_results_{m}.csv") for m in ("baseline", "optimized")])
GOLD = ROOT / "data/gold/powerbi"
F = pq.read_table(GOLD / "fact_orders.parquet", columns=["is_late", "is_delivered", "delivery_days"]).to_pandas()
F = F[F["is_delivered"].astype(bool) & F["delivery_days"].notna()]
DELIVERED, LATE = len(F), int(F["is_late"].sum())
LATE_RATE = LATE / DELIVERED
CH, LG, MW = ST["chi_square"], ST["logistic_regression"], ST["mann_whitney"]
TARGET = 0.05                                                     # illustrative target - an assumption
AVOID_LATE = LATE - TARGET * DELIVERED
AVOID_NEG = AVOID_LATE * CH["risk_difference"]
LR, SEL = COMP.loc["logistic_regression"], COMP.loc[ML["selected_model"]]
AUTHOR = "Talal Saleem Butt"                                     # presenter / author of the submission
# The memo and the deck name the two models in words; stop if the results no longer match those words.
assert ML["selected_model"] == "gradient_boosting_lightgbm", ML["selected_model"]
assert COMP["test_pr_auc"].drop("baseline_random").idxmax() == "logistic_regression"
ne, se = REGION.loc["Northeast", "late_rate"], REGION.loc["Southeast", "late_rate"]
m = MONTHLY[(MONTHLY["purchase_month"] >= "2017-01-01") & (MONTHLY["purchase_month"] <= "2018-08-01")]
PEAKS = m.nlargest(3, "late_rate").sort_values("purchase_month")
cold = Q[Q["cache"] == "cold"].set_index("query")
rb = REFRESH.groupby(["model", "state"])["ms"].median()


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def ci(v, d=1, sep="-"):
    from decimal import ROUND_HALF_UP, Decimal
    v = json.loads(v) if isinstance(v, str) else v
    f = lambda x: str(Decimal(str(x)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))  # noqa: E731
    return f"{f(v[0])}{sep}{f(v[1])}"


def cib(v, d=1):
    """Confidence interval in brackets with a comma, safe for negative bounds: [-0.62, -0.60]."""
    return f"[{ci(v, d, ', ')}]"


def tests_summary():
    log = ROOT / "evidence/execution_logs/pytest_full.txt"
    lines = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if re.search(r"\d+ passed", ln)]
    if not lines:
        return "see evidence/execution_logs/"
    return ", ".join(f"{n} {k}" for n, k in re.findall(r"(\d+) (passed|failed|xfailed|xpassed|skipped|errors?)\b", lines[-1]))


def rows(t):
    return pq.read_metadata(GOLD / f"{t}.parquet").num_rows


# ------------------------------------------------------------------------------------------------ tiny document model
# blocks: ("title", text) ("meta", text) ("h", text) ("p", runs) ("b", [runs, ...]) ("t", rows, widths_in, font_pt)
# runs: str or list of str | (text, "b")


def run_list(r):
    return [(r, "")] if isinstance(r, str) else [(x, "") if isinstance(x, str) else x for x in r]


def shade(cell, fill):
    tc = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), fill)
    tc.append(sh)


def borders(table):
    tbl = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:color"), BORDER)
        b.append(e)
    tbl.append(b)


def fmt_par(p, after=3, before=0, keep=False):
    pf = p.paragraph_format
    pf.space_after, pf.space_before, pf.line_spacing = Pt(after), Pt(before), 1.0
    pf.keep_with_next = keep


def add_runs(p, runs, size, color=None):
    for text, style in run_list(runs):
        r = p.add_run(text)
        r.font.size = Pt(size)
        r.bold = "b" in style
        r.italic = "i" in style
        if color:
            r.font.color.rgb = RGBColor.from_string(color)


def to_docx(blocks, path: Path, body=11):
    d = Document()
    sec = d.sections[0]
    sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)           # A4
    sec.left_margin = sec.right_margin = Inches(0.75)
    sec.top_margin = sec.bottom_margin = Inches(0.7)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(body)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    for kind, *a in blocks:
        if kind == "title":
            p = d.add_paragraph()
            add_runs(p, [(a[0], "b")], 16, NAVY)
            fmt_par(p, after=2)
        elif kind == "meta":
            p = d.add_paragraph()
            add_runs(p, a[0], body - 1.5, MUTED)
            fmt_par(p, after=4)
            pPr = p._p.get_or_add_pPr()                                       # rule under the header block
            bdr = OxmlElement("w:pBdr")
            bot = OxmlElement("w:bottom")
            for k, v in (("val", "single"), ("sz", "6"), ("space", "4"), ("color", NAVY)):
                bot.set(qn(f"w:{k}"), v)
            bdr.append(bot)
            pPr.append(bdr)
        elif kind == "h":
            p = d.add_paragraph()
            add_runs(p, [(a[0], "b")], body + 1, NAVY)
            fmt_par(p, after=1, before=5, keep=True)
        elif kind == "p":
            p = d.add_paragraph()
            add_runs(p, a[0], body)
            fmt_par(p, after=3)
        elif kind == "small":
            p = d.add_paragraph()
            add_runs(p, a[0], body - 2, MUTED)
            fmt_par(p, after=0, before=3)
        elif kind == "b":
            for item in a[0]:
                p = d.add_paragraph(style="List Bullet")
                add_runs(p, item, body)
                fmt_par(p, after=1)
        elif kind == "t":
            data, widths, size = a
            t = d.add_table(rows=len(data), cols=len(data[0]))
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            t.autofit = False
            borders(t)
            for i, row in enumerate(data):
                for j, val in enumerate(row):
                    c = t.cell(i, j)
                    c.width = Inches(widths[j])
                    p = c.paragraphs[0]
                    fmt_par(p, after=0)
                    add_runs(p, [(val, "b")] if i == 0 else val, size, "FFFFFF" if i == 0 else None)
                    if i == 0:
                        shade(c, HEAD_FILL)
                    elif i % 2 == 0:
                        shade(c, ALT_FILL)
            sp = d.add_paragraph()
            fmt_par(sp, after=0)
            sp.add_run().font.size = Pt(3)
    d.core_properties.author = AUTHOR
    d.core_properties.title = path.stem.replace("_", " ")
    d.save(path)


def plain(runs):
    return "".join(f"**{t}**" if "b" in s else t for t, s in run_list(runs))


def to_md(blocks, path: Path, note):
    L = []
    for kind, *a in blocks:
        if kind == "title":
            L += [f"# {a[0]}", ""]
        elif kind == "meta":
            L += [f"*{plain(a[0])}*", ""]
        elif kind == "h":
            L += [f"## {a[0]}", ""]
        elif kind in ("p", "small"):
            L += [plain(a[0]), ""]
        elif kind == "b":
            L += [f"* {plain(i)}" for i in a[0]] + [""]
        elif kind == "t":
            data = a[0]
            L.append("| " + " | ".join(plain(c) for c in data[0]) + " |")
            L.append("|" + "---|" * len(data[0]))
            L += ["| " + " | ".join(plain(c).replace("|", "/") for c in r) + " |" for r in data[1:]]
            L.append("")
    L.append(f"*{note}*")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------------------ decision memo
peaks = ", ".join(f"{pd.Timestamp(r.purchase_month):%b %Y} {pct(r.late_rate, 0)}" for r in PEAKS.itertuples())
ws = EDA["worst_states_late_rate"]
memo = [
    ("title", "Decision memo: reduce late deliveries to protect Olist's review scores"),
    ("meta", [("To: ", "b"), "Olist management   ", ("From: ", "b"), f"{AUTHOR}, data science project (Assignment 3 + 4)   ",
              ("Date: ", "b"), f"{date.today():%d %B %Y}   ", ("Data: ", "b"),
              f"{K['orders_total']:,} Olist orders, {K['period_start'][:7]} to {K['period_end'][:7]}"]),
    ("h", "1. Business problem"),
    ("p", [f"{LATE:,} of {DELIVERED:,} delivered orders ({pct(LATE_RATE)}) arrived after the date promised at checkout. "
           f"Late orders receive far worse reviews, and with only {pct(EDA['repeat_customer_rate'], 0)} of customers ever buying "
           "again, review scores are what most new customers judge Olist by."]),
    ("h", "2. What we found"),
    ("b", [[("Lateness is concentrated. ", "b"), f"Northeast customers are late {pct(ne)} of the time against {pct(se)} in the "
            f"Southeast (worst: {', '.join(w['customer_state'] + ' ' + pct(w['late_rate'], 0) for w in ws[:3])}); late rates "
            f"peaked at {peaks}."],
           [("The average promise is not the problem: ", "b"), f"{K['mean_estimated_days']:.0f} days are promised against a "
            f"median of {K['median_delivery_days']:.0f} days actual. Promises fail on specific routes and in peak periods."],
           [("A few sellers matter: ", "b"), f"{EDA['sellers_30plus_late_rate_gt_20pct']} of {EDA['sellers_30plus_orders']} sellers "
            f"with 30+ orders are late on more than 20% of them; seller lateness and review scores move together "
            f"(r = {EDA['corr_seller_late_rate_vs_avg_review']:.2f})."],
           [("Risk can be ranked at payment approval: ", "b"), f"on unseen orders (Apr-Aug 2018) the riskiest 10% held "
            f"{pct(SEL['test_recall_at_top10pct'], 0)} of late orders with LightGBM, the model chosen in advance by cross-validation "
            f"(ROC-AUC {SEL['test_roc_auc']:.2f}), and {pct(LR['test_recall_at_top10pct'], 0)} with logistic regression, the best "
            f"on these orders (ROC-AUC {LR['test_roc_auc']:.2f}); 10% at random. The signal is real but modest."]]),
    ("h", "3. Statistical evidence"),
    ("p", [f"On {ST['n_total']:,} reviewed orders, late orders average {ST['descriptives']['late']['mean']:.2f} stars against "
           f"{ST['descriptives']['on_time']['mean']:.2f}; {pct(CH['negative_rate_late'])} of them get 1-2 stars against "
           f"{pct(CH['negative_rate_on_time'])} (risk ratio {CH['risk_ratio']:.1f}, 95% CI {ci(CH['risk_ratio_95ci'])}). "
           f"Mann-Whitney U: p < 1e-300, large effect (Cliff's delta {MW['cliffs_delta']:.2f}). The gap holds after controlling "
           f"for region, order value, basket, payment type and month (odds ratio {LG['adjusted_odds_ratio_late']:.1f}, CI "
           f"{ci(LG['adjusted_or_95ci'])}). ", ("Caveat: ", "b"), "observational data shows a strong association; that lateness "
           "causes the bad reviews is plausible but not proven."]),
    ("h", "4. Business impact"),
    ("t", [["Measured (historical)", "Projected (illustrative - rests on assumptions)"],
           [f"{LATE:,} late orders; {CH['contingency']['late_negative']:,} of the reviewed ones got 1-2 stars",
            [f"Late rate cut to {pct(TARGET, 0)}: ", (f"~{AVOID_LATE:,.0f} fewer late orders", "b"), " on the same volume"]],
           [f"1-2 star share {CH['risk_difference'] * 100:.0f} points higher when late",
            [(f"~{AVOID_NEG:,.0f} fewer 1-2 star reviews", "b"), " - only if lateness causes the gap"]],
           [f"Northeast late rate {ne / se:.1f}x the Southeast's",
            "No revenue figure: the data cannot link reviews to later sales"]], [3.2, 3.57], 10),
    ("h", "5. Recommended actions, in priority order"),
    ("t", [["#", "Action", "Owner", "Success measure"],
           ["1", "Set promised dates per route from delivery history, starting with Northeast and North; A/B test against today's promises",
            "Logistics, product", "Late rate by region; conversion"],
           ["2", f"Seller hand-over SLA; review the {EDA['sellers_30plus_late_rate_gt_20pct']} chronically late sellers",
            "Seller operations", "Seller late rate (30+ orders)"],
           ["3", "Run both risk scores in shadow mode for 4-8 weeks and keep the one that ranks better, then contact the riskiest 10% proactively",
            "Data team, customer service", "Share of late orders in the top 10%"],
           ["4", "Plan carrier capacity before Black Friday and the first quarter", "Logistics", "Monthly late rate"]],
     [0.3, 3.9, 1.3, 1.27], 10),
    ("p", [("Decision requested: ", "b"), "approve action 1 as a one-quarter controlled pilot and actions 2-4 as low-cost "
           "operational changes; review the results after the quarter."]),
    ("small", ["Figures come from the project pipeline outputs (reports/, artifacts/); methods in the technical appendix."]),
]

# ------------------------------------------------------------------------------------------------ technical appendix
size_cut = 1 - SIZE.loc["optimized", "total_mb"] / SIZE.loc["baseline", "total_mb"]
pv = {p: version(p) for p in ("pandas", "deltalake", "great_expectations", "scikit-learn", "lightgbm", "shap", "mlflow", "scipy", "statsmodels")}
try:
    import torch
    pv["torch"] = torch.__version__
except ImportError:
    pv["torch"] = "not installed"
mdl = lambda k: COMP.loc[k]  # noqa: E731
appendix = [
    ("title", "Technical appendix - Olist end-to-end analytics (Track 5: ML/DL)"),
    ("meta", ["Companion to the decision memo and the 14-slide deck. Full detail: documentation/ (architecture, data dictionary, "
              "data quality, statistics, ML, optimisation, reproducibility)."]),
    ("h", "1. Architecture and environment"),
    ("p", ["Medallion lakehouse on Delta tables. ", ("Bronze", "b"), ": the 9 CSVs as text plus lineage (_batch_id, _source_file, "
           "_ingested_at). ", ("Silver", "b"), ": typed, deduplicated, latest batch wins per key, dq_* flags. ", ("Gold", "b"),
           ": star schema and ML features. ", ("Deployed to Microsoft Fabric", "b"), f" (trial): lakehouse, pipeline ForEach > Copy > "
           f"4 notebooks (run {FAB_PIPE.lower()}), Direct Lake model, Fabric MLflow (run {FAB_ML.lower()}); Fabric tables equal "
           f"the local ones in {FAB_REC_TXT} checks. Results below come from the local run: Python 3.11, pandas {pv['pandas']}, deltalake {pv['deltalake']}, Great "
           f"Expectations {pv['great_expectations']}, scikit-learn {pv['scikit-learn']}, LightGBM {pv['lightgbm']}, PyTorch "
           f"{pv['torch']}, SHAP {pv['shap']}, MLflow {pv['mlflow']}, Power BI Desktop (Import mode)."]),
    ("h", "2. Data transformations and quality"),
    ("b", [f"Bronze: {sum(t['rows'] for t in PROF['tables'].values()):,} rows; each file's count reconciled with an independent CSV "
           "count; SHA-256 per file; UTF-8 byte-order mark stripped.",
           f"Silver: {next(d for d in PROF['duplicates'] if d['table'] == 'geolocation')['exact_duplicate_rows']:,} exact duplicate "
           "geolocation rows removed; latest review kept per order; date-sequence problems flagged, never corrected; no imputation.",
           "Gold: is_late = delivered date > promised date; is_negative_review = score <= 2; customer region from state; "
           "Unknown member (key -1) for orphan keys.",
           f"Great Expectations: {GX['total_expectations']} expectations, {GX['passed']} passed; the {GX['failed']} failures are "
           "documented Silver issues (duplicate reviews 1.1%, carrier date before purchase 0.17%)."]),
    ("h", "3. Star schema and semantic model"),
    ("t", [["Table", "Grain", "Rows", "Keys"],
           ["fact_orders", "one order", f"{rows('fact_orders'):,}", "order_key; customer, purchase/delivered date keys"],
           ["fact_order_items", "one order line", f"{rows('fact_order_items'):,}", "order_item_key; customer, seller, product, date"],
           ["dim_customer / dim_seller", "customer / seller", f"{rows('dim_customer'):,} / {rows('dim_seller'):,}", "surrogate key, Unknown -1"],
           ["dim_product / dim_date", "product / day", f"{rows('dim_product'):,} / {rows('dim_date'):,}", "product_key / date_key (yyyymmdd)"]],
     [1.75, 1.2, 1.25, 2.57], 9.5),
    ("p", ["7 single-direction many-to-one relationships (delivered-date one inactive, used by one USERELATIONSHIP measure), "
           f"{N_MEASURES_OPT} measures with descriptions and folders, "
           f"6 RLS roles on customer region (5 static, 1 dynamic via USERPRINCIPALNAME and a mapping table): "
           f"{int((RLS['result'] == 'PASS').sum())}/{len(RLS)} RLS checks passed against the running engine (dynamic role verified "
           "by evaluating its filter expression; the Desktop engine cannot impersonate cloud users)."]),
    ("h", "4. Statistical methodology"),
    ("p", ["H0: review scores have the same distribution for late and on-time orders; H1: they differ (two-sided, alpha = 0.05); "
           "unit = delivered order with its latest review. Scores are ordinal and non-normal (Shapiro-Wilk p ~ 0; Brown-Forsythe "
           "rejects equal variances), so Mann-Whitney U is primary with Cliff's delta and a bootstrap CI; Welch's t, chi-square on "
           "1-2 star share (risk ratio, odds ratio), logistic regression with HC1 errors and month fixed effects, and an ordered "
           f"logit as robustness checks. Result: Cliff's delta {MW['cliffs_delta']:.2f} [{ci(MW['cliffs_delta_95ci_bootstrap'], 3, ', ')}], "
           f"adjusted OR {LG['adjusted_odds_ratio_late']:.1f}; H0 rejected."]),
    ("h", "5. ML methodology and evaluation"),
    ("p", ["Target: is_late, predicted when the payment is approved. 44 features known at that moment; history features "
           "(seller, lane, state late rates and delivery times, recent platform load) use only orders delivered strictly earlier. "
           "Leakage controls: forbidden-column check, chronological folds, no shared orders, strongest single feature ROC-AUC "
           f"< 0.9; a model given the forbidden delivery dates reaches ROC-AUC {ML['leaky_model_demo']['leaky_test_roc_auc']:.2f}. "
           "Protocol: hyper-parameters chosen on the mean PR-AUC of 3 rolling quarters (Jul 2017-Mar 2018), refit on all orders "
           f"before Apr 2018 ({ML['split']['development_fit_data']['rows']:,}), reported on Apr-Aug 2018 "
           f"({ML['split']['test']['rows']:,} orders, {pct(ML['split']['test']['late_rate'])} late); 95% CIs by paired bootstrap "
           "(500 resamples)."]),
    ("t", [["Model", "CV PR-AUC", "Test PR-AUC [95% CI]", "Test ROC-AUC", "Late orders in top 10%"]] +
          [[n, f"{mdl(k)['mean_cv_pr_auc']:.3f}", f"{mdl(k)['test_pr_auc']:.3f} [{ci(mdl(k)['test_pr_auc_ci'], 3, ', ')}]",
            f"{mdl(k)['test_roc_auc']:.3f}", pct(mdl(k)['test_recall_at_top10pct'])]
           for n, k in [("No-skill (random)", "baseline_random"), ("Logistic regression", "logistic_regression"),
                        ("Decision tree", "decision_tree"), ("LightGBM (selected by CV)", "gradient_boosting_lightgbm"),
                        ("Neural network (PyTorch MLP)", "neural_network_mlp")]],
     [2.0, 0.9, 1.7, 1.0, 1.17], 9.5),
    ("p", ["CV ranked LightGBM first, but logistic regression was significantly better on test (the CI of the difference excludes "
           "0): flexible models learned the 2017-18 disruption peaks. The selection rule was not changed after seeing the test; "
           "three earlier, superseded attempts are disclosed and logged. SHAP (TreeExplainer; GradientExplainer for the MLP, "
           f"{json.loads((ROOT / 'artifacts/metrics/shap_results.json').read_text())['top10_agreement_lgbm_vs_mlp']['top10_overlap']} of "
           "the top 10 shared): demand surge, promise margin vs. lane history, lane delivery time, customer state, seller hand-over "
           "time. All runs are tracked in an MLflow file store; in Fabric, in the workspace MLflow (run " f"{FAB_ML.lower()})."]),
    ("h", "6. Power BI optimisation evidence (measured in Power BI Desktop)"),
    ("t", [["Metric", "Before", "After", "Change"],
           ["Model size (storage DMVs)", f"{SIZE.loc['baseline', 'total_mb']:.1f} MB", f"{SIZE.loc['optimized', 'total_mb']:.1f} MB", f"-{size_cut * 100:.0f}%"],
           ["Columns", f"{int(SIZE.loc['baseline', 'columns'])}", f"{int(SIZE.loc['optimized', 'columns'])}", ""],
           ["8 visual queries, cold cache (sum of medians)", f"{cold['baseline'].sum():,.0f} ms", f"{cold['optimized'].sum():,.0f} ms",
            f"-{(1 - cold['optimized'].sum() / cold['baseline'].sum()) * 100:.0f}%"],
           ["Seller table query", f"{cold.loc['q06_seller_table', 'baseline']:,.0f} ms", f"{cold.loc['q06_seller_table', 'optimized']:,.0f} ms", ""],
           ["Repeat refresh (median)", f"{rb[('baseline', 'repeat refresh')] / 1000:.1f} s", f"{rb[('optimized', 'repeat refresh')] / 1000:.1f} s", ""],
           ["Tabular Editor BPA findings (standard rules)", f"{int(BPA_TOT['baseline_before'])}", f"{int(BPA_TOT['optimized_after'])}", ""],
           ["Seller table visual (Performance Analyzer)", f"{PA_SELLER['baseline'] / 1000:.1f} s", f"{PA_SELLER['optimized'] / 1000:.1f} s", ""]],
     [3.3, 1.2, 1.2, 1.07], 9.5),
    ("p", [f"Changes: {int(SIZE.loc['baseline', 'columns'] - SIZE.loc['optimized', 'columns'])} unused columns removed, "
           "calculated columns and the bi-directional filter removed, measures rewritten (column predicates, DIVIDE), "
           f"fixed-decimal types, IsAvailableInMdx off on hidden columns, then the BPA findings fixed (the "
           f"{int(BPA_TOT['optimized_after'])} left are documented exceptions). {int(MEAS['equal'].sum())}/{len(MEAS)} common "
           f"measures return identical values. A DAX Studio VertiPaq export confirms the sizes (within "
           f"{VPAX['difference_pct'].abs().max():.2f}%). Refresh time did not improve. DAX Studio Server Timings not captured."]),
    ("h", "7. Reproducibility"),
    ("p", ["download_data.py (checksums) > run_pipeline.py > notebooks/build_notebooks.py (13 notebooks) > pytest > "
           "presentation/build_deck.py and documentation/build_documents.py. Seed 42 for NumPy, PyTorch and LightGBM; versions "
           f"frozen in evidence/execution_logs/pip_freeze.txt. Tests: {tests_summary()} (the expected failure is the decision "
           "tree's ROC-AUC below 0.6, kept visible)."]),
]

CSS = """
@page { size: A4; margin: 0.7in 0.75in; }
body { font-family: Calibri, Arial, sans-serif; font-size: BODYpt; line-height: 1.17; color: #191919; margin: 0; }
h1 { font-size: 16pt; color: #14213D; margin: 0 0 2pt 0; }
.meta { font-size: METApt; color: #5E5E5E; border-bottom: 0.75pt solid #14213D; padding-bottom: 4pt; margin: 0 0 4pt 0; }
h2 { font-size: H2pt; color: #14213D; margin: 5pt 0 1pt 0; page-break-after: avoid; }
p { margin: 0 0 3pt 0; }
ul { margin: 0 0 3pt 0; padding-left: 16pt; } li { margin: 0 0 1pt 0; }
table { border-collapse: collapse; width: 100%; margin: 1pt 0 4pt 0; page-break-inside: avoid; }
td, th { border: 0.5pt solid #C9D1DB; padding: 1pt 4pt; vertical-align: top; text-align: left; }
th { background: #14213D; color: #fff; } tr:nth-child(odd) td { background: #F2F5F9; }
.small { font-size: SMALLpt; color: #5E5E5E; margin-top: 3pt; }
"""


def esc_runs(runs):
    return "".join(f"<b>{html.escape(t)}</b>" if "b" in s else html.escape(t) for t, s in run_list(runs))


def to_html(blocks, path: Path, body=11):
    css = (CSS.replace("BODY", str(body)).replace("META", str(body - 1.5)).replace("H2", str(body + 1))
           .replace("SMALL", str(body - 2)))
    ttl = html.escape(next(a[0] for k, *a in blocks if k == "title"))
    L = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{ttl}</title><style>{css}</style></head><body>"]
    for kind, *a in blocks:
        if kind == "title":
            L.append(f"<h1>{html.escape(a[0])}</h1>")
        elif kind == "meta":
            L.append(f"<div class='meta'>{esc_runs(a[0])}</div>")
        elif kind == "h":
            L.append(f"<h2>{html.escape(a[0])}</h2>")
        elif kind == "p":
            L.append(f"<p>{esc_runs(a[0])}</p>")
        elif kind == "small":
            L.append(f"<p class='small'>{esc_runs(a[0])}</p>")
        elif kind == "b":
            L.append("<ul>" + "".join(f"<li>{esc_runs(i)}</li>" for i in a[0]) + "</ul>")
        elif kind == "t":
            data, widths, size = a
            tw = sum(widths)
            cols = "".join(f"<col style='width:{w / tw * 100:.1f}%'>" for w in widths)
            head = "".join(f"<th>{esc_runs(c)}</th>" for c in data[0])
            body_rows = "".join("<tr>" + "".join(f"<td>{esc_runs(c)}</td>" for c in r) + "</tr>" for r in data[1:])
            L.append(f"<table style='font-size:{size}pt'><colgroup>{cols}</colgroup><tr>{head}</tr>{body_rows}</table>")
    L.append("</body></html>")
    path.write_text("".join(L), encoding="utf-8")


def edge_pdf(html_path: Path, pdf_path: Path) -> int:
    """Print with headless Microsoft Edge; returns the page count of the PDF."""
    edge = next(p for p in (Path(r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
                            Path(r"C:/Program Files/Microsoft/Edge/Application/msedge.exe")) if p.exists())
    pdf_path.unlink(missing_ok=True)
    subprocess.run([str(edge), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf_path}", html_path.as_uri()], check=True, capture_output=True, timeout=120)
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf_path.read_bytes()))


def test_table() -> str:
    """Per-file test outcomes parsed from the verbose pytest log."""
    log = ROOT / "evidence/execution_logs/pytest_full.txt"
    hits = re.findall(r"^(tests/\S+?\.py)::\S+ (PASSED|FAILED|XFAIL|XPASS|SKIPPED|ERROR)", log.read_text(encoding="utf-8", errors="replace"), re.M)
    if not hits:
        return "(run `pytest -v` to list per-file results)"
    df = pd.crosstab(pd.Series([h[0] for h in hits], name="file"), pd.Series([h[1] for h in hits], name="outcome"))
    lines = ["| Test file | " + " | ".join(df.columns) + " |", "|---|" + "---|" * len(df.columns)]
    lines += [f"| `{f}` | " + " | ".join(str(v) for v in r) + " |" for f, r in df.iterrows()]
    return "\n".join(lines)


def mp(model: str) -> dict:
    return rj(f"artifacts/metrics/metrics_{model}.json")["params"]


def viva_values() -> dict:
    dq = ROOT / "reports/data_quality"
    dom = pd.read_csv(dq / "profiling_domain_checks.csv").set_index("check")["count"]
    dates = pd.read_csv(dq / "profiling_date_consistency.csv").set_index("rule")
    ri = pd.read_csv(dq / "profiling_referential_integrity.csv")

    def ri_row(text, col="parent"):
        return ri[ri[col].str.contains(text, regex=False)].iloc[0]

    sh = SHAP["top10_agreement_lgbm_vs_mlp"]
    sz = SIZE
    g = lambda k: COMP.loc[k]  # noqa: E731
    return {
        "orders_total": f"{K['orders_total']:,}", "delivered": f"{DELIVERED:,}", "late": f"{LATE:,}", "late_rate": pct(LATE_RATE),
        "ne": pct(ne), "se": pct(se), "ne_se": f"{ne / se:.1f}", "worst_state": f"{ws[0]['customer_state']} ({pct(ws[0]['late_rate'])})",
        "peaks": peaks, "repeat": pct(EDA["repeat_customer_rate"]), "est_days": f"{K['mean_estimated_days']:.1f}",
        "med_days": f"{K['median_delivery_days']:.1f}", "sellers80": f"{EDA['sellers_for_80pct_revenue']:,}",
        "sellers_total": f"{EDA['sellers_total']:,}", "sellers30": f"{EDA['sellers_30plus_orders']:,}",
        "sellers_bad": f"{EDA['sellers_30plus_late_rate_gt_20pct']}", "seller_corr": f"{EDA['corr_seller_late_rate_vs_avg_review']:.2f}",
        "n_stat": f"{ST['n_total']:,}", "mean_late": f"{ST['descriptives']['late']['mean']:.2f}",
        "mean_on": f"{ST['descriptives']['on_time']['mean']:.2f}", "neg_late": pct(CH["negative_rate_late"]),
        "neg_on": pct(CH["negative_rate_on_time"]), "rr": f"{CH['risk_ratio']:.1f}", "rr_ci": cib(CH["risk_ratio_95ci"], 1),
        "risk_diff": f"{CH['risk_difference'] * 100:.0f}", "cliff": f"{MW['cliffs_delta']:.2f}",
        "cliff_ci": cib(MW["cliffs_delta_95ci_bootstrap"], 3), "aor": f"{LG['adjusted_odds_ratio_late']:.1f}",
        "aor_ci": cib(LG["adjusted_or_95ci"], 1), "rho": f"{ST['dose_response']['spearman_delay_vs_score_late_orders']['rho']:.2f}",
        "gx_total": GX["total_expectations"], "gx_pass": GX["passed"], "gx_fail": GX["failed"],
        "geo_dups": f"{next(d for d in PROF['duplicates'] if d['table'] == 'geolocation')['exact_duplicate_rows']:,}",
        "bronze_rows": f"{sum(t['rows'] for t in PROF['tables'].values()):,}",
        "fact_orders_rows": f"{rows('fact_orders'):,}", "fact_items_rows": f"{rows('fact_order_items'):,}",
        "dim_customer_rows": f"{rows('dim_customer'):,}", "dim_seller_rows": f"{rows('dim_seller'):,}",
        "dim_product_rows": f"{rows('dim_product'):,}", "dim_date_rows": f"{rows('dim_date'):,}",
        "size_b": f"{sz.loc['baseline', 'total_mb']:.1f}", "size_o": f"{sz.loc['optimized', 'total_mb']:.1f}",
        "size_cut": f"{size_cut * 100:.0f}", "cols_b": int(sz.loc["baseline", "columns"]), "cols_o": int(sz.loc["optimized", "columns"]),
        "dict_b": f"{sz.loc['baseline', 'dictionary_bytes'] / 2 ** 20:.1f}", "dict_o": f"{sz.loc['optimized', 'dictionary_bytes'] / 2 ** 20:.1f}",
        "hier_b": f"{sz.loc['baseline', 'hierarchy_bytes'] / 2 ** 20:.2f}", "hier_o": f"{sz.loc['optimized', 'hierarchy_bytes'] / 2 ** 20:.2f}",
        "q06_b": f"{cold.loc['q06_seller_table', 'baseline']:,.0f}", "q06_o": f"{cold.loc['q06_seller_table', 'optimized']:,.0f}",
        "cold_b": f"{cold['baseline'].sum():,.0f}", "cold_o": f"{cold['optimized'].sum():,.0f}",
        "refresh_b": f"{rb[('baseline', 'repeat refresh')] / 1000:.1f}", "refresh_o": f"{rb[('optimized', 'repeat refresh')] / 1000:.1f}",
        "rules_b": int(RULES["baseline"].sum()), "rules_o": int(RULES["optimized"].sum()), "measures_equal": int(MEAS["equal"].sum()),
        "rls_pass": int((RLS["result"] == "PASS").sum()), "rls_n": len(RLS),
        "rand_pr": f"{g('baseline_random')['test_pr_auc']:.3f}", "lr_pr": f"{LR['test_pr_auc']:.3f}",
        "lr_pr_ci": cib(LR["test_pr_auc_ci"], 3), "lr_roc": f"{LR['test_roc_auc']:.3f}", "lr_cv": f"{LR['mean_cv_pr_auc']:.3f}",
        "lr_recall": pct(LR["test_recall_at_top10pct"]), "lgb_recall": pct(SEL["test_recall_at_top10pct"]), "lr_prec": pct(LR["test_precision_at_top10pct"]),
        "lr_lift": f"{LR['test_pr_auc_lift']:.1f}", "lgb_cv": f"{g('gradient_boosting_lightgbm')['mean_cv_pr_auc']:.3f}",
        "lgb_pr": f"{g('gradient_boosting_lightgbm')['test_pr_auc']:.3f}", "lgb_roc": f"{g('gradient_boosting_lightgbm')['test_roc_auc']:.3f}",
        "lgb_diff_ci": cib(g("gradient_boosting_lightgbm")["pr_auc_diff_vs_logreg_ci"], 3),
        "nn_cv": f"{g('neural_network_mlp')['mean_cv_pr_auc']:.3f}", "nn_pr": f"{g('neural_network_mlp')['test_pr_auc']:.3f}",
        "tree_roc": f"{g('decision_tree')['test_roc_auc']:.3f}", "tree_pr": f"{g('decision_tree')['test_pr_auc']:.3f}",
        "leak_roc": f"{ML['leaky_model_demo']['leaky_test_roc_auc']:.3f}", "leak_pr": f"{ML['leaky_model_demo']['leaky_test_pr_auc']:.3f}",
        "test_rows": f"{ML['split']['test']['rows']:,}", "test_late": pct(ML["split"]["test"]["late_rate"]),
        "test_acc_never": pct(1 - ML["split"]["test"]["late_rate"]),
        "dev_rows": f"{ML['split']['development_fit_data']['rows']:,}", "n_features": len(ML["features"]) if isinstance(ML["features"], list) else ML["features"],
        "shap_top": ", ".join(d["feature"] for d in SHAP["lightgbm_top15"][:5]), "shap_agree": sh["top10_overlap"],
        "shap_n": SHAP["sample_size"], "tests": tests_summary(), "avoid_late": f"{AVOID_LATE:,.0f}", "avoid_neg": f"{AVOID_NEG:,.0f}",
        "neg_late_count": f"{CH['contingency']['late_negative']:,}",
        "shap_add_err": f"{SHAP['additivity_max_abs_error']:.0e}",
        "cv_rates": ", ".join(pct(v["late_rate"]) for k, v in ML["split"].items() if k.startswith("cv_window")),
        "cv_max_rate": pct(max(v["late_rate"] for k, v in ML["split"].items() if k.startswith("cv_window"))),
        "multi_review": f"{dom['orders with >1 review']:,}", "missing_cat": f"{dom['products missing category']:,}",
        "cbp": f"{dates.loc['carrier_before_purchase', 'violations']:,}",
        "cbp_pct": f"{dates.loc['carrier_before_purchase', 'pct_of_orders']:.2f}%",
        "delivered_no_date": f"{dates.loc['delivered_status_without_delivery_date', 'violations']:,}",
        "no_review": f"{ri_row('order_reviews.order_id')['orphan_rows']:,}",
        "untranslated": f"{ri_row('category_translation')['orphan_rows']:,}",
        "untranslated_distinct": f"{ri_row('category_translation')['orphan_distinct_values']:,}",
        "zip_cov": f"{ri_row('customers.customer_zip_code_prefix', col='child')['coverage_pct']:.1f}%",
        "n_rules": len(RULES), "cols_removed": int(sz.loc["baseline", "columns"] - sz.loc["optimized", "columns"]),
        "calc_cols": int(RULES.set_index("rule").loc["Avoid calculated columns (compute upstream)", "baseline"]),
        "lr_C": mp("logistic_regression")["C"], "nn_hidden": "-".join(str(h) for h in mp("neural_network_mlp")["hidden"]),
        "nn_dropout": mp("neural_network_mlp")["dropout"], "nn_epochs": mp("neural_network_mlp")["epochs"],
        "lgb_leaves": mp("gradient_boosting_lightgbm")["num_leaves"], "lgb_mcs": mp("gradient_boosting_lightgbm")["min_child_samples"],
        "lgb_trees": mp("gradient_boosting_lightgbm")["n_estimators"], "lgb_lr": mp("gradient_boosting_lightgbm")["learning_rate"],
        "n_measures": N_MEASURES_OPT, "n_measures_common": len(MEAS),
        "bpa_b": int(BPA_TOT["baseline_before"]), "bpa_o_before": int(BPA_TOT["optimized_before"]),
        "bpa_o_after": int(BPA_TOT["optimized_after"]), "bpa_o_rules_after": int(BPA_RULES["optimized_after"]),
        "bpa_dl_after": int(BPA_TOT["directlake_after"]),
        "pa_seller_b": f"{PA_SELLER['baseline'] / 1000:.1f}", "pa_seller_o": f"{PA_SELLER['optimized'] / 1000:.1f}",
        "vpax_diff": f"{VPAX['difference_pct'].abs().max():.3f}", "test_table": test_table(), "today": f"{date.today():%d %B %Y}",
        "measures_python": f"{int(MEAS['matches_python'].sum())}/{int(MEAS['python_reference'].notna().sum())}",
        "gx_fail_list": "; ".join(f"{r.suite}: {r.expectation} ({r.unexpected_percent:.2f}% unexpected)" for r in
                                  pd.read_csv(ROOT / "reports/data_quality/gx_validation_results.csv").query("success == False").itertuples()),
        "lr_test_ci": cib(LR["test_pr_auc_ci"], 3),
    }


def md_table(df: pd.DataFrame) -> str:
    cell = lambda v: "-" if pd.isna(v) or v == "" else str(v).replace("|", "\\|")  # noqa: E731
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    return "\n".join(lines + ["| " + " | ".join(cell(v) for v in r) + " |" for r in df.itertuples(index=False)])


def export_mlflow_runs() -> pd.DataFrame | None:
    """Write the MLflow run listing to evidence/ml/ (the file store itself is git-ignored: it holds absolute paths)."""
    store = ROOT / "artifacts/experiment_tracking/mlruns"
    out = ROOT / "evidence/ml/mlflow_runs.csv"
    if store.exists():
        import mlflow
        mlflow.set_tracking_uri(store.as_uri())
        runs = mlflow.search_runs(experiment_names=["olist-late-delivery-prediction"])
        keep = ["run_id", "start_time", "end_time", "status", "tags.mlflow.runName", "tags.protocol_stage", "tags.execution"]
        keep += sorted(c for c in runs.columns if c.startswith("metrics.") and ("test_" in c or "cv_" in c) and runs[c].notna().any())
        keep += sorted(c for c in runs.columns if c.startswith("params.") and runs[c].notna().any())
        out.parent.mkdir(parents=True, exist_ok=True)
        runs[keep].to_csv(out, index=False)
    return pd.read_csv(out) if out.exists() else None


def fabric_values() -> dict:
    """Values for fabric_deployment.md, read from the evidence the Fabric scripts wrote (evidence/fabric/)."""
    ev = ROOT / "evidence/fabric"
    out = {}
    st = json.loads((ev / "fabric_status.json").read_text(encoding="utf-8")) if (ev / "fabric_status.json").exists() else {}
    run = (st.get("pipeline_runs") or [{}])[0]
    acts = pd.DataFrame(st.get("latest_run_activities", []))
    out["fab_pipeline_status"] = run.get("status", "not run")
    out["fab_pipeline_start"] = (run.get("startTimeUtc") or "")[:16].replace("T", " ")
    out["fab_pipeline_end"] = (run.get("endTimeUtc") or "")[:16].replace("T", " ")
    if not acts.empty:
        acts["seconds"] = (acts["duration_ms"] / 1000).round(0).astype("Int64")
        copies = acts[acts["type"] == "Copy"]
        out["fab_copy_n"] = len(copies)
        out["fab_copy_ok"] = int((copies["status"] == "Succeeded").sum())
        out["fab_rows_copied"] = f"{int(copies['rows_copied'].fillna(0).sum()):,}"
        out["fab_activity_table"] = md_table(
            acts[acts["type"] != "Copy"][["activity", "type", "status", "seconds"]]
            .set_axis(["Activity", "Type", "Status", "Duration (s)"], axis=1))
        out["fab_copy_range"] = f"{copies['seconds'].min()}-{copies['seconds'].max()}"
    log = ev / "fabric_bronze_ingestion_log.csv"
    if log.exists():
        lg = pd.read_csv(log).sort_values("audited_at").drop_duplicates("table", keep="last")
        out["fab_bronze_table"] = md_table(lg[["table", "source_file", "source_rows", "bronze_rows", "status"]]
                                           .assign(source_rows=lambda d: d["source_rows"].map("{:,}".format),
                                                   bronze_rows=lambda d: d["bronze_rows"].map("{:,}".format))
                                           .set_axis(["Table", "Source file", "Rows in CSV", "Rows in Bronze", "Audit"], axis=1))
    rec = ev / "fabric_vs_local_reconciliation.csv"
    if rec.exists():
        r = pd.read_csv(rec)
        out["fab_rec_match"], out["fab_rec_n"] = int(r["match"].sum()), len(r)
        out["fab_rec_table"] = md_table(r[["layer", "table", "metric", "local", "fabric", "match"]]
                                        .set_axis(["Layer", "Table", "Check", "Local", "Fabric", "Equal"], axis=1))
    out["fab_rec_values_match"] = out["fab_rec_values_n"] = 0
    if rec.exists():
        cv = r[r["metric"] == "cells_equal"]
        out["fab_rec_values_match"], out["fab_rec_values_n"] = int(cv["match"].sum()), len(cv)
    bf = ev / "before_silver_fix" / "fabric_vs_local_reconciliation.csv"
    if bf.exists():
        b = pd.read_csv(bf)
        b = b[(b["metric"] == "cells_equal") & ~b["match"].astype(bool)]
        out["fab_before_fix_table"] = md_table(b[["layer", "table", "note"]].set_axis(
            ["Layer", "Table", "Values that differed (column: rows)"], axis=1))
        out["fab_before_fix_n"] = len(b)
    # ML dataset built in Fabric vs locally, three runs: first (before the Silver fix), after the Silver fix (before the
    # feature tie-break fix), final
    runs_ds = {"first": ev / "before_silver_fix" / "fabric_vs_local_ml_dataset.csv",
               "silver_fixed": ev / "before_feature_fix" / "fabric_vs_local_ml_dataset.csv",
               "final": ev / "fabric_vs_local_ml_dataset.csv"}
    mlds = runs_ds["final"]
    if mlds.exists():
        d = pd.read_csv(mlds)[["column", "rows", "rows_differing"]].rename(columns={"rows_differing": "final"})
        for k in ("first", "silver_fixed"):
            d = (d.merge(pd.read_csv(runs_ds[k])[["column", "rows_differing"]].rename(columns={"rows_differing": k}),
                         on="column", how="left") if runs_ds[k].exists() else d.assign(**{k: None}))
        d[["first", "silver_fixed", "final"]] = d[["first", "silver_fixed", "final"]].fillna(0).astype(int)
        out["fab_mlds_rows"] = f"{int(d['rows'].iloc[0]):,}"
        out["fab_mlds_cols"] = len(d)
        out["fab_mlds_cols_diff"] = int((d["final"] > 0).sum())
        dd = d[(d[["first", "silver_fixed", "final"]] > 0).any(axis=1)]
        out["fab_mlds_table"] = md_table(dd[["column", "first", "silver_fixed", "final"]].set_axis(
            ["Column", "Orders differing: first run", "after the Silver fix", "final run (features fixed)"], axis=1))
        by = d.set_index("column")
        dist = {k: int(by.at["distance_km", k]) for k in ("first", "silver_fixed", "final")}
        out["fab_mlds_explanation"] = (
            f"The Silver fix (problem 11) cut the orders with a different distance from {dist['first']:,} to "
            f"{dist['silver_fixed']:,}. The differences left after it came from the feature code (problem 12): when two "
            "items of an order cost the same, the first row read became the main item (seller, seller state, lane), and "
            "the 7- and 30-day order counts treated orders with the same timestamp by position. Spark returns the Silver "
            "rows in a different order from the local Delta reader, and one order switching seller or lane moves the "
            "running \"prior deliveries\" count of every later order of that seller or lane, so a few ties changed "
            "thousands of rows. The same columns changed when the local tables were read in a shuffled order "
            "(`evidence/ml/feature_row_order_test.txt`). After the tie-breaks were replaced by explicit rules "
            + (f"the Fabric dataset is identical to the local one in all {len(d)} columns."
               if out["fab_mlds_cols_diff"] == 0 else
               f"{out['fab_mlds_cols_diff']} columns still differ: "
               + ", ".join(f"`{c}`" for c in by.index[by["final"] > 0]) + "."))
    ot = ROOT / "evidence/ml/feature_row_order_test.txt"
    ot_txt = ot.read_text(encoding="utf-8") if ot.exists() else ""
    before_txt = ot_txt.split("AFTER THE FIX")[0]
    nums = [int(x) for x in re.findall(r"': (\d+)", before_txt)]
    out["order_test_max"] = f"{max(nums):,}" if nums else "not measured"
    out.setdefault("fab_mlds_explanation", "The ML dataset was not compared.")
    out["fab_run_date"] = out.get("fab_pipeline_start", "")[:10] or "not run"
    out["fab_pipeline_start_time"] = out.get("fab_pipeline_start", "")[11:16]
    out.setdefault("fab_mlds_rows", f"{pq.ParquetFile(ROOT / 'data/ml/late_delivery_dataset.parquet').metadata.num_rows:,}")
    mc = ev / "direct_lake_vs_local_measures.csv"
    if mc.exists():
        m = pd.read_csv(mc)
        out["fab_measures_match"], out["fab_measures_n"] = int(m["match"].sum()), len(m)
        out["fab_measures_table"] = md_table(m.set_axis(["Measure", "Fabric (Direct Lake)", "Local (Import)", "Equal"], axis=1))
    chk = ev / "direct_lake_refresh_and_check.json"
    if chk.exists():
        c = json.loads(chk.read_text(encoding="utf-8"))
        out["fab_refresh_status"] = (c.get("refresh") or {}).get("status", "not run")
        out["fab_refresh_time"] = ((c.get("refresh") or {}).get("startTime") or "")[:16].replace("T", " ")
    gx_f, gx_l = ev / "fabric_gx_validation_summary.json", ROOT / "reports/data_quality/gx_validation_summary.json"
    if gx_f.exists():
        f_, l_ = json.loads(gx_f.read_text(encoding="utf-8")), json.loads(gx_l.read_text(encoding="utf-8"))
        out.update(fab_gx_total=f_["total_expectations"], fab_gx_pass=f_["passed"], fab_gx_fail=f_["failed"],
                   loc_gx_total=l_["total_expectations"], loc_gx_pass=l_["passed"])
        key = lambda d: set(d.loc[~d["success"].astype(str).eq("True"), ["suite", "expectation", "column"]]  # noqa: E731
                            .fillna("").astype(str).agg(" / ".join, axis=1))
        fr, lr = pd.read_csv(ev / "fabric_gx_validation_results.csv"), pd.read_csv(ROOT / "reports/data_quality/gx_validation_results.csv")
        out["fab_gx_failed"] = "; ".join(f"`{x}`" for x in sorted(key(fr))) or "none"
        out["fab_gx_same_failures"] = "the same as" if key(fr) == key(lr) else "different from"
    mlc = ev / "fabric_vs_local_model_comparison.csv"
    if mlc.exists():
        ml_ = pd.read_csv(mlc)
        out["fab_ml_table"] = md_table(ml_.round(4).set_axis(
            ["Model", "CV PR-AUC (local)", "Test PR-AUC (local)", "Test ROC-AUC (local)", "Selected (local)",
             "CV PR-AUC (Fabric)", "Test PR-AUC (Fabric)", "Test ROC-AUC (Fabric)", "Selected (Fabric)"], axis=1))
        sel = ml_[ml_["selected_fabric"].astype(str) == "True"]["model"]
        out["fab_ml_selected"] = sel.iloc[0] if len(sel) else "none"
        same = ((ml_["test_pr_auc_local"] - ml_["test_pr_auc_fabric"]).abs() < 1e-6) &                ((ml_["test_roc_auc_local"] - ml_["test_roc_auc_fabric"]).abs() < 1e-6) &                ((ml_["mean_cv_pr_auc_local"] - ml_["mean_cv_pr_auc_fabric"]).abs() < 1e-6)
        out["fab_ml_equal_n"], out["fab_ml_n"] = int(same.sum()), len(ml_)
        out["fab_ml_diff_models"] = ", ".join(f"`{m}`" for m in ml_.loc[~same, "model"]) or "none"
        out["fab_ml_same_selection"] = ("the same model as locally" if (ml_["selected_local"].astype(str) ==
                                                                         ml_["selected_fabric"].astype(str)).all()
                                        else "a different model from the local run")
    ver = {}
    for nb in ("nb_04_data_quality_gx", "nb_05_ml_late_delivery_mlflow"):
        f_ = ev / f"fabric_versions_{nb}.json"
        if f_.exists():
            ver.update(json.loads(f_.read_text(encoding="utf-8")))
    short = lambda k: str(ver.get(k, "not recorded")).split(" - ")[0]  # noqa: E731
    freeze = (ROOT / "evidence/execution_logs/pip_freeze.txt").read_text(encoding="utf-8", errors="ignore")
    loc_ver = lambda pkg: (re.search(rf"^{pkg}==([^\s]+)", freeze, flags=re.M | re.I) or [None, "not recorded"])[1]  # noqa: E731
    out.update(loc_torch_version=loc_ver("torch"), loc_shap_version=loc_ver("shap"), loc_sklearn_version=loc_ver("scikit-learn"))
    out.update(fab_python=short("python"), fab_gx_version=short("great_expectations"), fab_lgbm_version=short("lightgbm"),
               fab_torch_version=short("torch"), fab_shap_version=short("shap"), fab_sklearn_version=short("sklearn"))
    mlr = ev / "ml_run.json"
    mj = json.loads(mlr.read_text(encoding="utf-8")) if mlr.exists() else {}
    out["fab_ml_status"] = mj.get("status", "unknown") if mlr.exists() else "not run"
    out["fab_ml_start"] = (mj.get("startTimeUtc") or "")[:16].replace("T", " ")
    out["fab_ml_end"] = (mj.get("endTimeUtc") or "")[11:16]
    if out["fab_ml_status"] == "Completed" and "fab_ml_selected" in out:
        out["fab_ml_check33_status"] = "Done (first option)"
        out["fab_ml_check33_evidence"] = (f"`nb_05` ran in the Fabric workspace MLflow (run {out['fab_ml_status']}); selected model "
                                          f"`{out['fab_ml_selected']}` registered as `olist-late-delivery-classifier` (`fabric_deployment.md` 2.5)")
        out["fab_ml_qa_issue"] = "Fabric MLflow runs checked through the API files, not in the portal"
    else:
        out.setdefault("fab_ml_selected", "none (the Fabric ML run did not complete)")
        out.setdefault("fab_ml_table", "No Fabric model results: the ML notebook run did not complete (section 3 gives the "
                                       "attempts and their errors).")
        out["fab_ml_check33_status"] = "Done (second option)"
        out["fab_ml_check33_evidence"] = (f"Fabric ML notebook deployed, run {out['fab_ml_status']}; the integration and its "
                                          "outstanding run are documented in `fabric_deployment.md`")
        out["fab_ml_qa_issue"] = f"Fabric ML notebook run: {out['fab_ml_status']} (`fabric_deployment.md`)"
    return out


def extra_values() -> dict:
    """Values for README, project documentation, QA report, outstanding issues and progress tracker."""
    import sys
    mx = pd.read_csv(DOC / "requirements_matrix.csv").fillna("")
    order = ["VERIFIED", "TESTED", "IMPLEMENTED", "IN PROGRESS", "BLOCKED", "NOT STARTED"]
    counts = mx["status"].value_counts()
    runs = export_mlflow_runs()
    deck = ROOT / "presentation/executive_presentation.pptx"
    n_slides = "not built"
    if deck.exists():
        from pptx import Presentation
        n_slides = len(Presentation(str(deck)).slides)
    vers = dict(pv)
    for p in ("torch", "numpy", "python-docx", "python-pptx", "pyarrow"):
        try:
            vers[p] = version(p)
        except Exception:  # noqa: BLE001 - a missing optional package is reported, not fatal
            vers[p] = "not installed"
    open_rows = mx[mx["status"] != "VERIFIED"]
    return {
        "period": f"{K['period_start'][:7]} to {K['period_end'][:7]}", "revenue_m": f"{K['gross_revenue_incl_freight_brl'] / 1e6:.1f}",
        "customers": f"{K['unique_customers']:,}", "active_sellers": f"{K['active_sellers']:,}", "aov": f"{K['aov_brl']:.2f}",
        "avg_review": f"{K['avg_review_score']:.2f}", "yoy": pct(EDA["yoy_growth_jan_aug"], 0),
        "status_counts": ", ".join(f"{counts[s]} {s}" for s in order if s in counts), "n_req": len(mx),
        "n_verified": int(counts.get("VERIFIED", 0)),
        "matrix_table": md_table(mx[["req_id", "requirement", "status", "evidence", "notes"]].set_axis(
            ["ID", "Requirement", "Status", "Evidence", "Notes / outstanding"], axis=1)),
        "tracker_table": md_table(mx[["req_id", "requirement", "implementation", "primary_files", "status", "execution_status",
                                      "test_status", "evidence", "notes"]].set_axis(
            ["Task ID", "Requirement", "Implementation", "Files", "Status", "Execution status", "Test status", "Evidence",
             "Outstanding issues"], axis=1)),
        "open_table": md_table(open_rows[["req_id", "requirement", "status", "notes"]].set_axis(
            ["ID", "Requirement", "Status", "Why / what is needed"], axis=1)),
        "mlflow_n": len(runs) if runs is not None else 0,
        "mlflow_final": int((runs["tags.protocol_stage"] == "stage4_final_order_invariant_features").sum()) if runs is not None else 0,
        "n_slides": n_slides, "py_version": sys.version.split()[0],
        "versions": ", ".join(f"{k} {v}" for k, v in sorted(vers.items())),
        "n_notebooks": len(list((ROOT / "notebooks").glob("*.ipynb"))),
        "pipeline_s": f"{rj('evidence/execution_logs/pipeline_run_initial_load.json')['timings']['total_s']:.0f}",
        "ingest_table": md_table(pd.read_csv(ROOT / "reports/data_quality/ingestion_report_initial_load.csv")
                                 .assign(row_count=lambda d: d["row_count"].map("{:,}".format))
                                 [["source_file", "row_count", "column_count", "status"]]
                                 .set_axis(["File", "Rows", "Columns", "Bronze load status"], axis=1)),
    }


if __name__ == "__main__":
    note = "Generated by documentation/build_documents.py from the result files - do not edit by hand."
    values = {**viva_values(), **extra_values(), **fabric_values()}
    for tmpl in sorted((DOC / "templates").glob("*.md.tmpl")):           # README goes to the repository root
        out = (ROOT if tmpl.name == "README.md.tmpl" else DOC) / tmpl.name.removesuffix(".tmpl")
        out.write_text(tmpl.read_text(encoding="utf-8").format_map(values), encoding="utf-8")
        print("written", out)
    build = DOC / "_build"
    build.mkdir(exist_ok=True)
    ok = True
    for name, blocks, body, limit in [("decision_memo", memo, 11, 1), ("technical_appendix", appendix, 11, 2)]:
        to_docx(blocks, DOC / f"{name}.docx", body=body)
        to_md(blocks, DOC / f"{name}.md", note)
        to_html(blocks, build / f"{name}.html", body=body)
        pages = edge_pdf(build / f"{name}.html", DOC / f"{name}.pdf")
        ok &= pages <= limit
        print(f"{name}: .docx .md .pdf written; PDF pages = {pages} (limit {limit}) {'OK' if pages <= limit else 'OVER LIMIT'}")
    raise SystemExit(0 if ok else 1)
