"""Reconcile the Fabric lakehouse tables with the local Delta tables (read-only).

    python fabric/deploy/fabric_reconcile.py [--out evidence/fabric/fabric_vs_local_reconciliation.csv]

Reads every Silver and Gold Delta table straight from OneLake (deltalake + an Azure CLI storage token) and compares
row counts, the sums of the main numeric columns and every value (rows matched by their business key; lineage columns
starting with "_" excluded) with the same tables written locally by `run_pipeline.py`.  It also compares the ML dataset
the Fabric ML notebook built with the local one (evidence/fabric/fabric_vs_local_ml_dataset.csv).
It also compares the measure values returned by the Direct Lake check query (evidence/fabric/
direct_lake_refresh_and_check.json, written by deploy_fabric.py --run) with the local Power BI model's values.
Nothing in Fabric is changed.
"""
from __future__ import annotations

import argparse
import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import requests
from deltalake import DeltaTable, QueryBuilder

from deploy_fabric import ROOT, STATE, token

SILVER = ["customers", "sellers", "geolocation", "zip_centroids", "orders", "order_items", "order_payments",
          "order_reviews", "products", "category_translation"]
GOLD = ["dim_date", "dim_customer", "dim_seller", "dim_product", "fact_orders", "fact_order_items", "security_user_region"]
SUMS = {"fact_order_items": ["price", "freight_value", "item_total"], "fact_orders": ["payment_value", "order_value"],
        "order_items": ["price", "freight_value"], "order_payments": ["payment_value"]}
FLAGS = {"fact_orders": ["is_delivered", "is_late", "is_revenue_order"], "fact_order_items": ["is_revenue_order"]}
KEYS = {"customers": ["customer_id"], "sellers": ["seller_id"], "geolocation": None, "zip_centroids": ["zip_code_prefix"],
        "orders": ["order_id"], "order_items": ["order_id", "order_item_id"],
        "order_payments": ["order_id", "payment_sequential"], "order_reviews": ["review_id", "order_id"],
        "products": ["product_id"], "category_translation": ["product_category_name"], "dim_date": ["date_key"],
        "dim_customer": ["customer_id"], "dim_seller": ["seller_id"], "dim_product": ["product_id"],
        "fact_orders": ["order_id"], "fact_order_items": ["order_id", "order_item_id"],
        "security_user_region": ["user_principal_name"], "ml_late_delivery_dataset": ["order_id"]}


def read_fabric(uri: str, opts: dict) -> pd.DataFrame:
    """Fabric writes Delta tables with deletion vectors, which the plain deltalake reader rejects; QueryBuilder
    (DataFusion) applies them."""
    for attempt in range(3):                      # OneLake reads occasionally fail with a transient network error
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                res = QueryBuilder().register("t", DeltaTable(uri, storage_options=opts)).execute("SELECT * FROM t")
            return (res.read_all() if hasattr(res, "read_all") else pa.Table.from_batches(res)).to_pandas()
        except Exception as e:
            if "log files" in str(e) or attempt == 2:   # table missing, or still failing after 3 tries
                raise
            time.sleep(10)


def stats(df: pd.DataFrame, name: str) -> dict:
    out = {"rows": len(df)}
    for c in SUMS.get(name, []):
        out[f"sum_{c}"] = round(float(pd.to_numeric(df[c]).sum()), 2)
    for c in FLAGS.get(name, []):
        out[f"count_{c}"] = int(df[c].astype(bool).sum())
    return out


def _norm(s: pd.Series) -> pd.Series:
    """Comparable form of a column: naive timestamps, floats for numbers and booleans, text otherwise."""
    if pd.api.types.is_datetime64_any_dtype(s):
        s = pd.to_datetime(s)
        return s.dt.tz_localize(None) if s.dt.tz is not None else s
    if pd.api.types.is_bool_dtype(s) or pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s.astype("float64"), errors="coerce")
    if s.dropna().map(type).isin([bool]).all() and s.notna().any():     # object column of True/False/None
        return s.map(lambda x: float(x) if x is not None and x == x else float("nan"))
    return s.where(s.notna(), "<NA>").astype(str)


def value_diffs(local: pd.DataFrame, remote: pd.DataFrame, keys: list[str] | None) -> tuple[int, dict]:
    """Number of cells compared and, per column, how many values differ (rows matched by key after sorting)."""
    cols = [c for c in local.columns if not c.startswith("_")]
    keys = keys or cols
    missing = [c for c in cols if c not in remote.columns]
    if missing or len(local) != len(remote):
        return len(local) * len(cols), {"missing columns or row count differs": len(missing) or abs(len(local) - len(remote))}
    def by_key(df: pd.DataFrame) -> pd.DataFrame:
        # Sort on floats rounded to 9 decimals: a coordinate parsed one binary digit apart (pandas vs Spark CSV parsing)
        # would otherwise swap neighbouring rows of a table that has no key (geolocation) and pair the wrong rows.
        k = df[keys].apply(lambda s: s.round(9) if pd.api.types.is_float_dtype(s) else s)
        return df.loc[k.sort_values(keys, kind="stable").index, cols].reset_index(drop=True)

    l, r = by_key(local), by_key(remote)
    out = {}
    for c in cols:
        a, b = _norm(l[c]), _norm(r[c])
        if a.dtype.kind in "fiu" and b.dtype.kind in "fiu":
            n = int((~np.isclose(a.to_numpy(float), b.to_numpy(float), rtol=1e-9, atol=1e-9, equal_nan=True)).sum())
        elif a.dtype.kind == "M" and b.dtype.kind == "M":
            n = int(((a != b) & ~(a.isna() & b.isna())).sum())
        else:
            n = int((a.astype(str) != b.astype(str)).sum())
        if n:
            out[c] = n
    return len(l) * len(cols), out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    st = json.loads(STATE.read_text())
    opts = {"bearer_token": token("https://storage.azure.com"), "use_fabric_endpoint": "true"}
    base = f"abfss://{st['workspace_id']}@onelake.dfs.fabric.microsoft.com/{st['lakehouse_id']}/Tables"
    rows = []
    for layer, names in (("silver", SILVER), ("gold", GOLD)):
        for n in names:
            fabric_name = f"silver_{n}" if layer == "silver" else n
            local = DeltaTable(str(ROOT / "data" / layer / n)).to_pandas()
            try:
                remote = read_fabric(f"{base}/{fabric_name}", opts)
            except Exception as e:  # table missing in Fabric
                rows.append({"layer": layer, "table": n, "metric": "rows", "local": len(local), "fabric": None,
                             "match": False, "note": str(e)[:150]})
                continue
            ls, fs = stats(local, n), stats(remote, n)
            for k in ls:
                rows.append({"layer": layer, "table": n, "metric": k, "local": ls[k], "fabric": fs.get(k),
                             "match": ls[k] == fs.get(k), "note": ""})
            cells, diff = value_diffs(local, remote, KEYS.get(n))
            rows.append({"layer": layer, "table": n, "metric": "cells_equal", "local": cells,
                         "fabric": cells - sum(diff.values()), "match": not diff,
                         "note": "; ".join(f"{c}: {k}" for c, k in diff.items())})
    df = pd.DataFrame(rows)
    if a.out:
        for extra in ("bronze_ingestion_log", "dq_gx_results"):   # Fabric-side audit tables, kept as evidence
            try:
                read_fabric(f"{base}/{extra}", opts).to_csv(a.out.parent / f"fabric_{extra}.csv", index=False)
            except Exception as e:
                print("could not read", extra, str(e)[:150])
        a.out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(a.out, index=False)
    print(df.to_string(index=False))
    print(f"\n{int(df['match'].sum())} of {len(df)} checks match")

    check = ROOT / "evidence" / "fabric" / "direct_lake_refresh_and_check.json"
    local = ROOT / "reports" / "optimization" / "measure_values_check.csv"
    if a.out and check.exists() and local.exists():
        res = json.loads(check.read_text(encoding="utf-8"))
        row = res["check_query"]["results"][0]["tables"][0]["rows"][0]
        loc = pd.read_csv(local).drop_duplicates("measure").set_index("measure")["value_optimized"]
        m = pd.DataFrame([{"measure": k.strip("[]"), "fabric_direct_lake": v, "local_import_model": loc.get(k.strip("[]"))}
                          for k, v in row.items()])
        m["match"] = (m["fabric_direct_lake"] - m["local_import_model"]).abs() < 1e-6
        m.to_csv(a.out.parent / "direct_lake_vs_local_measures.csv", index=False)
        print("\n" + m.to_string(index=False))

    if a.out:   # the ML dataset the Fabric ML notebook built from the Fabric Silver tables
        try:
            fm = read_fabric(f"{base}/ml_late_delivery_dataset", opts)
            lm = pd.read_parquet(ROOT / "data" / "ml" / "late_delivery_dataset.parquet")
            cells, diff = value_diffs(lm, fm, KEYS["ml_late_delivery_dataset"])
            pd.DataFrame([{"column": c, "rows_differing": diff.get(c, 0), "rows": len(lm)} for c in lm.columns]).to_csv(
                a.out.parent / "fabric_vs_local_ml_dataset.csv", index=False)
            print(f"\nML dataset: {len(fm)} rows in Fabric, {len(lm)} locally; columns differing: {diff or 'none'}")
        except Exception as e:
            print("could not compare the ML dataset:", str(e)[:150])

    if a.out:   # result files the Fabric notebooks wrote under the lakehouse Files area (same package, same paths)
        files = f"https://onelake.dfs.fabric.microsoft.com/{st['workspace_id']}/{st['lakehouse_id']}/Files"
        h = {"Authorization": f"Bearer {opts['bearer_token']}"}
        for rel, name in (("reports/data_quality/gx_validation_summary.json", "fabric_gx_validation_summary.json"),
                          ("reports/data_quality/gx_validation_results.csv", "fabric_gx_validation_results.csv"),
                          ("artifacts/metrics/model_comparison.csv", "fabric_model_comparison.csv"),
                          ("artifacts/metrics/shap_importance_lightgbm.csv", "fabric_shap_importance_lightgbm.csv"),
                          ("evidence/fabric_versions_nb_04_data_quality_gx.json", "fabric_versions_nb_04_data_quality_gx.json"),
                          ("evidence/fabric_versions_nb_05_ml_late_delivery_mlflow.json",
                           "fabric_versions_nb_05_ml_late_delivery_mlflow.json")):
            r = requests.get(f"{files}/{rel}", headers=h, timeout=120)
            print(rel, "->", name if r.ok else f"not found ({r.status_code})")
            if r.ok:
                (a.out.parent / name).write_bytes(r.content)
        fm, lm = a.out.parent / "fabric_model_comparison.csv", ROOT / "artifacts" / "metrics" / "model_comparison.csv"
        if fm.exists():
            cols = ["model", "mean_cv_pr_auc", "test_pr_auc", "test_roc_auc", "selected"]
            cmp_ = pd.read_csv(lm)[cols].merge(pd.read_csv(fm)[cols], on="model", suffixes=("_local", "_fabric"))
            cmp_.to_csv(a.out.parent / "fabric_vs_local_model_comparison.csv", index=False)
            print("\n" + cmp_.to_string(index=False))


if __name__ == "__main__":
    main()
