"""Turn the raw engine measurements (PbiProbe output) into the before/after optimisation tables.

Inputs  : powerbi/optimization/measurements/{baseline,optimized}/  (vertipaq DMV dumps, bench.csv, refresh_run*.txt,
          measures_eval.csv, <model>_model.vpax from DAX Studio), reports/optimization/model_rules_*.csv,
          rls_test_results_*.csv, bpa_comparison.csv, evidence/powerbi/performance_analyzer_*_drilldown.json
Outputs : reports/optimization/*.csv and reports/optimization/optimization_results.md

Model size follows the VertiPaq Analyzer convention: column data (segments) + dictionaries + attribute/user hierarchies
+ relationship structures, all read from the engine's storage DMVs.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
MEAS = ROOT / "powerbi" / "optimization" / "measurements"
OUT = ROOT / "reports" / "optimization"
MODELS = ["baseline", "optimized"]
STRIP = re.compile(r"\s*\(\d+\)$")


def clean(s: str) -> str:
    return STRIP.sub("", str(s))


def storage(model: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    d = MEAS / model / "vertipaq"
    seg = pd.read_csv(d / "segments.csv", dtype=str)
    col = pd.read_csv(d / "columns.csv", dtype=str)
    seg["USED_SIZE"] = seg["USED_SIZE"].astype(int)
    seg["RECORDS_COUNT"] = seg["RECORDS_COUNT"].astype(int)
    col["DICTIONARY_SIZE"] = col["DICTIONARY_SIZE"].astype(int)
    tid = seg["TABLE_ID"].str.strip()
    seg["kind"] = "data"
    seg.loc[tid.str.startswith("H$"), "kind"] = "hierarchy"
    seg.loc[tid.str.startswith("U$"), "kind"] = "user_hierarchy"
    seg.loc[tid.str.startswith("R$"), "kind"] = "relationship"
    col = col[col["COLUMN_TYPE"] == "BASIC_DATA"].copy()
    col["table"], col["column"] = col["DIMENSION_NAME"], col["ATTRIBUTE_NAME"]
    name_of = {(t, cid.strip()): n for t, cid, n in zip(col["DIMENSION_NAME"], col["COLUMN_ID"], col["ATTRIBUTE_NAME"])}
    seg["table"] = seg["DIMENSION_NAME"]
    cid = seg["COLUMN_ID"].str.strip()
    hier = seg["kind"] == "hierarchy"
    cid[hier] = tid[hier].str.split("$").str[2].str.strip()
    seg["column"] = [name_of.get((t, c), clean(c)) for t, c in zip(seg["table"], cid)]
    return seg, col


def size_tables():
    totals, per_col, per_table = [], [], []
    for m in MODELS:
        seg, col = storage(m)
        data = seg[seg["kind"] == "data"].groupby(["table", "column"])["USED_SIZE"].sum()
        hier = seg[seg["kind"] == "hierarchy"].groupby(["table", "column"])["USED_SIZE"].sum()
        dic = col.groupby(["table", "column"])["DICTIONARY_SIZE"].sum()
        c = pd.concat({"data_bytes": data, "dictionary_bytes": dic, "hierarchy_bytes": hier}, axis=1).fillna(0)
        c = c[~c.index.get_level_values("column").str.startswith("RowNumber")]
        c["total_bytes"] = c.sum(axis=1)
        c = c.reset_index().assign(model=m)
        per_col.append(c)
        rows = seg[seg["kind"] == "data"].groupby("table")["RECORDS_COUNT"].max()
        t = c.groupby("table")[["data_bytes", "dictionary_bytes", "hierarchy_bytes", "total_bytes"]].sum()
        t["relationship_bytes"] = seg[seg["kind"] == "relationship"].groupby("table")["USED_SIZE"].sum()
        t["user_hierarchy_bytes"] = seg[seg["kind"] == "user_hierarchy"].groupby("table")["USED_SIZE"].sum()
        t = t.fillna(0)
        t["total_bytes"] = t[["data_bytes", "dictionary_bytes", "hierarchy_bytes", "relationship_bytes",
                              "user_hierarchy_bytes"]].sum(axis=1)
        t["rows"] = rows
        t["columns"] = c.groupby("table").size()
        per_table.append(t.reset_index().assign(model=m))
        totals.append({"model": m, "columns": int(len(c)),
                       "data_bytes": int(c["data_bytes"].sum()), "dictionary_bytes": int(c["dictionary_bytes"].sum()),
                       "hierarchy_bytes": int(c["hierarchy_bytes"].sum()),
                       "relationship_bytes": int(t["relationship_bytes"].sum()),
                       "user_hierarchy_bytes": int(t["user_hierarchy_bytes"].sum()),
                       "total_bytes": int(t["total_bytes"].sum())})
    tot = pd.DataFrame(totals)
    tot["total_mb"] = (tot["total_bytes"] / 1024 ** 2).round(2)
    return tot, pd.concat(per_table), pd.concat(per_col)


def bench_table():
    rows = []
    for m in MODELS:
        b = pd.read_csv(MEAS / m / "bench.csv")
        g = b.groupby(["query", "cache"])["ms"].agg(["median", "min", "max", "count"]).reset_index()
        g["rows"] = b.groupby(["query", "cache"])["rows"].first().values
        rows.append(g.assign(model=m))
    long = pd.concat(rows)
    wide = long.pivot_table(index=["query", "cache"], columns="model", values="median").reset_index()
    wide["change_pct"] = ((wide["optimized"] - wide["baseline"]) / wide["baseline"] * 100).round(1)
    rows_check = long.pivot_table(index=["query", "cache"], columns="model", values="rows").reset_index()
    wide["same_row_count"] = (rows_check["baseline"] == rows_check["optimized"]).values
    tot = long.groupby(["model", "cache"])["median"].sum().unstack()
    return long, wide, tot


def refresh_table():
    rows = []
    for m in MODELS:
        for f in sorted((MEAS / m).glob("refresh_run*.txt")):
            ms = int(f.read_text().split()[-1])
            rows.append({"model": m, "run": f.stem, "ms": ms})
    df = pd.DataFrame(rows)
    # Each model was opened once and refreshed 5 times in a row (2026-12-09).  The first refresh after Power BI
    # Desktop opens the file includes Power Query / engine start-up.
    df["state"] = ["first refresh after opening the file" if r == "refresh_run1" else "repeat refresh"
                   for r in df["run"]]
    return df


def vpax_check(tot: pd.DataFrame) -> pd.DataFrame:
    """Cross-check the DMV-based model size with DAX Studio's VertiPaq Analyzer export (.vpax) of the same model."""
    rows = []
    for m in MODELS:
        f = MEAS / m / f"{m}_model.vpax"
        if not f.exists():
            continue
        with zipfile.ZipFile(f) as z:
            view = json.loads(z.read("DaxVpaView.json").decode("utf-8-sig"))
        vpax_bytes = int(sum(t["TableSize"] for t in view["Tables"]))
        dmv_bytes = int(tot.set_index("model").loc[m, "total_bytes"])
        rows.append({"model": m, "vpax_total_bytes": vpax_bytes, "dmv_total_bytes": dmv_bytes,
                     "difference_pct": round((vpax_bytes - dmv_bytes) / dmv_bytes * 100, 3)})
    return pd.DataFrame(rows)


def perf_analyzer() -> pd.DataFrame:
    """Per-visual durations from the Performance Analyzer exports (Drilldown page, 'Refresh visuals')."""
    rows = []
    for m in MODELS:
        f = ROOT / "evidence" / "powerbi" / f"performance_analyzer_{m}_drilldown.json"
        if not f.exists():
            continue
        ev = json.loads(f.read_text(encoding="utf-8-sig"))["events"]
        ts = lambda s: pd.Timestamp(s)  # noqa: E731
        parent = {e["id"]: e.get("parentId") for e in ev}
        dur = lambda e: (ts(e["end"]) - ts(e["start"])).total_seconds() * 1000  # noqa: E731
        # status 1 = completed; a visual still loading when recording started is cancelled (status 3) and skipped
        containers = {e["id"]: e for e in ev if e["name"] == "Visual Container Lifecycle" and e.get("end")
                      and e["metrics"].get("status") == 1}

        def owner(i):
            while i is not None and i not in containers:
                i = parent.get(i)
            return i

        parts = {}
        for e in ev:
            if e["name"] in ("Execute DAX Query", "Render") and e.get("end"):
                c = owner(e["id"])
                if c:
                    parts.setdefault(c, {}).setdefault(e["name"], 0.0)
                    parts[c][e["name"]] += dur(e)
        for cid, c in containers.items():
            total = dur(c)
            dax = parts.get(cid, {}).get("Execute DAX Query", 0.0)
            render = parts.get(cid, {}).get("Render", 0.0)
            rows.append({"model": m, "visual": c["metrics"].get("visualTitle"), "total_ms": round(total),
                         "dax_query_ms": round(dax), "visual_display_ms": round(render),
                         "other_ms": round(total - dax - render)})
    return pd.DataFrame(rows)


def bpa_section() -> list[str]:
    comp = OUT / "bpa_comparison.csv"
    if not comp.exists():
        return ["Tabular Editor BPA has not been run (powerbi/tools/run_bpa.py)."]
    c = pd.read_csv(comp)
    exc = pd.read_csv(ROOT / "powerbi" / "optimization" / "bpa" / "bpa_exceptions.csv")
    tot = c.drop(columns=["category", "rule", "severity"]).sum()
    return ["Tabular Editor 2 (command line) Best Practice Analyzer with Microsoft's standard rule set "
            "(powerbi/optimization/bpa/BPARules.json).  'before' = the models as first submitted, 'after' = after fixing "
            "the findings in model_spec.py / build_semantic_model.py.  The baseline is the historical draft and is not "
            "fixed.", "",
            "Findings in total: " + ", ".join(f"{k} {int(v)}" for k, v in tot.items()) + ".", "",
            md(c), "", "### Findings kept on purpose (documented exceptions)", "", md(exc)]


def measure_check():
    a = pd.read_csv(MEAS / "baseline" / "measures_eval.csv")
    b = pd.read_csv(MEAS / "optimized" / "measures_eval.csv")
    m = a[["measure", "value", "error"]].merge(b[["measure", "value", "error"]], on="measure",
                                               suffixes=("_baseline", "_optimized"))
    num = lambda s: pd.to_numeric(s, errors="coerce")
    # the optimized model stores money/day columns as fixed decimal (4 decimal places): compare at that precision
    m["equal"] = (num(m["value_baseline"]) - num(m["value_optimized"])).abs().fillna(0) < 5e-4
    m.loc[num(m["value_baseline"]).isna(), "equal"] = m["value_baseline"] == m["value_optimized"]
    eda = json.loads((ROOT / "reports" / "business_insights" / "eda_summary.json").read_text())
    st = json.loads((ROOT / "reports" / "statistical_analysis" / "statistical_results.json").read_text())
    k = eda["kpis"]
    ref = {"Total Revenue": k["gross_revenue_incl_freight_brl"], "Product Revenue (GMV)": k["gmv_price_brl"],
           "Freight Revenue": k["freight_brl"], "Total Payments": k["payments_brl"], "Average Order Value": k["aov_brl"],
           "Total Orders": k["orders_revenue"], "All Orders": k["orders_total"],
           "Total Customers": k["unique_customers"], "Active Sellers": k["active_sellers"],
           "Delivered Orders": k["delivered_orders"], "Late Delivery Rate": k["late_rate"],
           "Avg Delivery Days": k["mean_delivery_days"], "Avg Promised Days": k["mean_estimated_days"],
           "Average Review Score": k["avg_review_score"], "Repeat Customer Rate": eda["repeat_customer_rate"],
           "Avg Review - Late": st["descriptives"]["late"]["mean"],
           "Avg Review - On Time": st["descriptives"]["on_time"]["mean"],
           "Negative Review Rate - Late": st["chi_square"]["negative_rate_late"],
           "Negative Review Rate - On Time": st["chi_square"]["negative_rate_on_time"]}
    m["python_reference"] = m["measure"].map(ref)
    r = num(m["python_reference"])
    v = num(m["value_optimized"])
    m["matches_python"] = None
    has = r.notna()
    m.loc[has, "matches_python"] = ((v[has] - r[has]).abs() <= (r[has].abs() * 5e-4 + 1e-3))
    return m


def rules_table():
    out = []
    for m, f in [("baseline", "model_rules_baseline.csv"), ("optimized", "model_rules_optimized.csv")]:
        df = pd.read_csv(OUT / f)
        out.append(df.groupby("rule").size().rename(m))
    t = pd.concat(out, axis=1).fillna(0).astype(int).reset_index()
    return t.sort_values("baseline", ascending=False)


def md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join("" if pd.isna(v) else (f"{v:,}" if isinstance(v, int) else str(v)) for v in r) + " |")
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tot, per_table, per_col = size_tables()
    tot.to_csv(OUT / "model_size_comparison.csv", index=False)
    per_table.to_csv(OUT / "model_size_by_table.csv", index=False)
    per_col.sort_values(["model", "total_bytes"], ascending=[True, False]).to_csv(OUT / "model_size_by_column.csv", index=False)
    long, wide, btot = bench_table()
    long.to_csv(OUT / "query_benchmark_raw_summary.csv", index=False)
    wide.to_csv(OUT / "query_benchmark_comparison.csv", index=False)
    ref = refresh_table()
    ref.to_csv(OUT / "refresh_times.csv", index=False)
    mc = measure_check()
    mc.to_csv(OUT / "measure_values_check.csv", index=False)
    rules = rules_table()
    rules.to_csv(OUT / "model_rules_comparison.csv", index=False)
    rls = pd.concat([pd.read_csv(OUT / f"rls_test_results_{m}.csv") for m in MODELS])
    rep10 = pd.concat([pd.read_csv(MEAS / m / "bench_q04_repeat10.csv").assign(model=m) for m in MODELS])
    rep10 = rep10.groupby(["model", "cache"])["ms"].agg(["median", "min", "max", "count"]).reset_index()
    rep10.to_csv(OUT / "query_benchmark_q04_repeat10.csv", index=False)
    rsum = ref.groupby(["model", "state"])["ms"].agg(["median", "min", "max", "count"]).reset_index()
    vp = vpax_check(tot)
    vp.to_csv(OUT / "vpax_size_check.csv", index=False)
    pa = perf_analyzer()
    pa.to_csv(OUT / "performance_analyzer_drilldown.csv", index=False)
    pa_w = (pa.pivot_table(index="visual", columns="model", values=["total_ms", "dax_query_ms"], aggfunc="max")
            if len(pa) else pd.DataFrame())
    if len(pa_w):
        pa_w.columns = [f"{a}_{b}" for a, b in pa_w.columns]
        pa_w = pa_w.reset_index().sort_values(pa_w.columns[0], ascending=False)

    b, o = tot.set_index("model").loc["baseline"], tot.set_index("model").loc["optimized"]
    size_red = (1 - o["total_bytes"] / b["total_bytes"]) * 100
    top = per_col[per_col["model"] == "baseline"].sort_values("total_bytes", ascending=False).head(10)
    top = top.assign(kept_in_optimized=top.apply(
        lambda r: bool(((per_col["model"] == "optimized") & (per_col["table"] == r["table"]) &
                        (per_col["column"] == r["column"])).any()), axis=1))
    rep = ["# Optimisation results (generated by powerbi/tools/summarize_measurements.py)", "",
           "All numbers are read from Power BI Desktop's local Analysis Services engine (version "
           "2.160.1151.0) on the student's laptop.  'Baseline' = the first script-generated draft of the model; "
           "'Optimized' = the submitted model.  Both import the same Gold Parquet snapshot.  Both models were "
           "measured back to back in one session on 2026-12-09 (baseline first, then optimized), each in its own "
           "Power BI Desktop instance; earlier sessions are archived under powerbi/optimization/measurements/ "
           "(*_2026-12-07, optimized_2026-12-08_first_run) and show that absolute timings on this laptop vary by "
           "up to 2-3x between sessions.", "",
           "## Model size (VertiPaq storage DMVs)", "", md(tot), "",
           f"Total in-memory size: **{b['total_mb']} MB -> {o['total_mb']} MB ({size_red:.1f}% smaller)**; "
           f"columns {int(b['columns'])} -> {int(o['columns'])}.", "",
           "Cross-check with DAX Studio's VertiPaq Analyzer export (.vpax, sum of table sizes) of the same models:", "",
           md(vp) if len(vp) else "(no .vpax files)", "",
           "### Ten largest columns in the baseline", "",
           md(top[["table", "column", "data_bytes", "dictionary_bytes", "hierarchy_bytes", "total_bytes",
                   "kept_in_optimized"]].astype({"data_bytes": int, "dictionary_bytes": int, "hierarchy_bytes": int,
                                                 "total_bytes": int})), "",
           "## Query timings (8 report queries, 5 runs each, median ms)", "",
           "Cold = engine cache cleared (XMLA ClearCache) before the run; warm = same query repeated immediately.", "",
           md(wide), "",
           "Sum of medians (ms):", "", md(btot.reset_index()), "",
           "### Repeat measurement of q04_city_drill (10 runs per model)", "",
           "In the full benchmark q04 was slower in the optimized model in both measurement sessions (2026-12-07 and "
           "2026-12-09), consistently across the 5 runs.  Measured alone, 10 times per model, it was not.  The cause "
           "has not been established, so q04 is reported as no improvement.", "",
           md(rep10), "",
           "## Performance Analyzer (Power BI Desktop, Drilldown page, Refresh visuals)", "",
           "Exported JSON in evidence/powerbi/; durations per visual in ms (DAX query = 'Execute DAX Query').  The "
           "optimized capture was taken on 2026-12-08 23:48 and the baseline capture on 2026-12-09 00:15 (local time); "
           "the four slicers are shown as one row (largest of the four).", "",
           md(pa_w) if len(pa_w) else "(no Performance Analyzer exports)", "",
           "## Refresh (import from Parquet)", "", md(ref), "", md(rsum), "",
           "## Best Practice Analyzer (Tabular Editor 2)", "", *bpa_section(), "",
           "## Interim model-quality rule checks (project's own 11 BPA-style rules, kept for reference)", "",
           md(rules), "",
           "## Measure results: baseline vs optimized vs independent Python computation", "",
           f"{int(mc['equal'].sum())}/{len(mc)} measures common to both models return the same value (to the 4-decimal "
           "precision of the fixed-decimal type used in the optimized model); "
           f"{int((mc['matches_python'] == True).sum())}/{int(mc['python_reference'].notna().sum())} "  # noqa: E712
           "checked measures match the Python EDA/statistics results.", "",
           "## Row-level security tests", "",
           f"{int((rls['result'] == 'PASS').sum())}/{len(rls)} checks passed across both models "
           "(details: rls_test_results_*.csv).", ""]
    (OUT / "optimization_results.md").write_text("\n".join(rep), encoding="utf-8")
    print("\n".join(rep))


if __name__ == "__main__":
    main()
