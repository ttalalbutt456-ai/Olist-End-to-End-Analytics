"""Stage 2A - Data profiling of the Bronze layer.

Produces column-level statistics, duplicate analysis, outlier counts, referential
integrity checks and date-sequence consistency checks.  Every finding is computed from
the data; the report is written to reports/data_quality/.
"""
from __future__ import annotations

import pandas as pd

from .config import BRAZIL_LAT, BRAZIL_LNG, BRONZE_DIR, REPORTS_DIR, SOURCE_FILES, STATE_TO_REGION
from .ingestion import META_COLS
from .utils import df_to_markdown, get_logger, read_delta, write_json

log = get_logger("profiling")

NUMERIC_COLS = {
    "geolocation": ["geolocation_lat", "geolocation_lng"],
    "order_items": ["order_item_id", "price", "freight_value"],
    "order_payments": ["payment_sequential", "payment_installments", "payment_value"],
    "order_reviews": ["review_score"],
    "products": ["product_name_lenght", "product_description_lenght", "product_photos_qty",
                 "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"],
}
DATE_COLS = {
    "orders": ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
               "order_delivered_customer_date", "order_estimated_delivery_date"],
    "order_items": ["shipping_limit_date"],
    "order_reviews": ["review_creation_date", "review_answer_timestamp"],
}


def load_bronze(table: str, latest_batch_only: bool = False) -> pd.DataFrame:
    df = read_delta(BRONZE_DIR / table)
    if latest_batch_only:
        df = df[df["_batch_id"] == df["_batch_id"].max()]
    return df


def column_profile(table: str, df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    data = df.drop(columns=[c for c in META_COLS if c in df.columns])
    n = len(data)
    for col in data.columns:
        s = data[col]
        r = {"table": table, "column": col, "rows": n, "nulls": int(s.isna().sum()),
             "null_pct": round(100 * s.isna().mean(), 3), "distinct": int(s.nunique(dropna=True)),
             "min": None, "max": None, "mean": None, "iqr_outliers": None, "parse_failures": None,
             "example": str(s.dropna().iloc[0]) if s.notna().any() else None}
        if col in NUMERIC_COLS.get(table, []):
            num = pd.to_numeric(s, errors="coerce")
            r["parse_failures"] = int((num.isna() & s.notna()).sum())
            r["min"], r["max"], r["mean"] = num.min(), num.max(), round(num.mean(), 4)
            q1, q3 = num.quantile([0.25, 0.75])
            iqr = q3 - q1
            r["iqr_outliers"] = int(((num < q1 - 1.5 * iqr) | (num > q3 + 1.5 * iqr)).sum())
        elif col in DATE_COLS.get(table, []):
            dt = pd.to_datetime(s, errors="coerce", format="%Y-%m-%d %H:%M:%S")
            r["parse_failures"] = int((dt.isna() & s.notna()).sum())
            r["min"], r["max"] = str(dt.min()), str(dt.max())
        else:
            lens = s.dropna().str.len()
            if len(lens):
                r["min"], r["max"] = int(lens.min()), int(lens.max())  # string length range
        rows.append(r)
    return pd.DataFrame(rows)


def duplicate_profile(table: str, df: pd.DataFrame) -> dict:
    data = df.drop(columns=[c for c in META_COLS if c in df.columns])
    key = SOURCE_FILES[table]["key"]
    out = {"table": table, "rows": len(data), "exact_duplicate_rows": int(data.duplicated().sum())}
    if key:
        out["key"] = "+".join(key)
        out["duplicate_keys"] = int(data.duplicated(subset=key).sum())
    return out


def referential_integrity(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Child -> parent foreign key coverage between the Olist tables."""
    checks = [
        ("orders.customer_id", t["orders"]["customer_id"], "customers.customer_id", t["customers"]["customer_id"]),
        ("order_items.order_id", t["order_items"]["order_id"], "orders.order_id", t["orders"]["order_id"]),
        ("order_items.product_id", t["order_items"]["product_id"], "products.product_id", t["products"]["product_id"]),
        ("order_items.seller_id", t["order_items"]["seller_id"], "sellers.seller_id", t["sellers"]["seller_id"]),
        ("order_payments.order_id", t["order_payments"]["order_id"], "orders.order_id", t["orders"]["order_id"]),
        ("order_reviews.order_id", t["order_reviews"]["order_id"], "orders.order_id", t["orders"]["order_id"]),
        ("products.product_category_name", t["products"]["product_category_name"].dropna(),
         "category_translation.product_category_name", t["category_translation"]["product_category_name"]),
        ("customers.customer_zip_code_prefix", t["customers"]["customer_zip_code_prefix"].str.zfill(5),
         "geolocation.geolocation_zip_code_prefix", t["geolocation"]["geolocation_zip_code_prefix"].str.zfill(5)),
        ("sellers.seller_zip_code_prefix", t["sellers"]["seller_zip_code_prefix"].str.zfill(5),
         "geolocation.geolocation_zip_code_prefix", t["geolocation"]["geolocation_zip_code_prefix"].str.zfill(5)),
    ]
    rows = []
    for child_name, child, parent_name, parent in checks:
        parent_set = set(parent.dropna())
        orphan_mask = ~child.isin(parent_set)
        rows.append({"child": child_name, "parent": parent_name, "child_rows": int(len(child)),
                     "orphan_rows": int(orphan_mask.sum()),
                     "orphan_distinct_values": int(child[orphan_mask].nunique()),
                     "coverage_pct": round(100 * (1 - orphan_mask.mean()), 3)})
    # Reverse coverage: orders without items / payments / reviews
    o = t["orders"]["order_id"]
    for name, child in [("order_items", t["order_items"]["order_id"]),
                        ("order_payments", t["order_payments"]["order_id"]),
                        ("order_reviews", t["order_reviews"]["order_id"])]:
        missing = ~o.isin(set(child))
        rows.append({"child": "orders.order_id", "parent": f"{name}.order_id (orders lacking {name})",
                     "child_rows": int(len(o)), "orphan_rows": int(missing.sum()),
                     "orphan_distinct_values": int(o[missing].nunique()),
                     "coverage_pct": round(100 * (1 - missing.mean()), 3)})
    return pd.DataFrame(rows)


def date_consistency(orders: pd.DataFrame) -> pd.DataFrame:
    d = {c: pd.to_datetime(orders[c], errors="coerce") for c in DATE_COLS["orders"]}
    status = orders["order_status"]
    rules = {
        "approved_before_purchase": d["order_approved_at"] < d["order_purchase_timestamp"],
        "carrier_before_approval": d["order_delivered_carrier_date"] < d["order_approved_at"],
        "carrier_before_purchase": d["order_delivered_carrier_date"] < d["order_purchase_timestamp"],
        "delivered_before_carrier": d["order_delivered_customer_date"] < d["order_delivered_carrier_date"],
        "delivered_before_purchase": d["order_delivered_customer_date"] < d["order_purchase_timestamp"],
        "estimated_before_purchase": d["order_estimated_delivery_date"] < d["order_purchase_timestamp"],
        "delivered_status_without_delivery_date": (status == "delivered") & d["order_delivered_customer_date"].isna(),
        "delivered_status_without_approval": (status == "delivered") & d["order_approved_at"].isna(),
        "delivery_date_on_non_delivered_status": (status != "delivered") & d["order_delivered_customer_date"].notna(),
        "canceled_but_delivered_date": (status == "canceled") & d["order_delivered_customer_date"].notna(),
    }
    return pd.DataFrame([{"rule": k, "violations": int(v.sum()),
                          "pct_of_orders": round(100 * v.mean(), 4)} for k, v in rules.items()])


def domain_checks(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    g = t["geolocation"]
    lat = pd.to_numeric(g["geolocation_lat"], errors="coerce")
    lng = pd.to_numeric(g["geolocation_lng"], errors="coerce")
    items = t["order_items"]
    pay = t["order_payments"]
    prods = t["products"]
    rows = [
        ("geolocation points outside Brazil bounding box",
         int((~lat.between(*BRAZIL_LAT) | ~lng.between(*BRAZIL_LNG)).sum())),
        ("customer_state not a valid Brazilian UF", int((~t["customers"]["customer_state"].isin(STATE_TO_REGION)).sum())),
        ("seller_state not a valid Brazilian UF", int((~t["sellers"]["seller_state"].isin(STATE_TO_REGION)).sum())),
        ("order_items price <= 0", int((pd.to_numeric(items["price"]) <= 0).sum())),
        ("order_items freight_value < 0", int((pd.to_numeric(items["freight_value"]) < 0).sum())),
        ("order_items freight_value == 0", int((pd.to_numeric(items["freight_value"]) == 0).sum())),
        ("payments payment_value == 0", int((pd.to_numeric(pay["payment_value"]) == 0).sum())),
        ("payments installments == 0", int((pd.to_numeric(pay["payment_installments"]) == 0).sum())),
        ("payments type 'not_defined'", int((pay["payment_type"] == "not_defined").sum())),
        ("products weight_g == 0", int((pd.to_numeric(prods["product_weight_g"]) == 0).sum())),
        ("products missing category", int(prods["product_category_name"].isna().sum())),
        ("zip prefixes stored with <5 digits (leading zero lost) - customers",
         int((t["customers"]["customer_zip_code_prefix"].str.len() < 5).sum())),
        ("zip prefixes stored with <5 digits (leading zero lost) - sellers",
         int((t["sellers"]["seller_zip_code_prefix"].str.len() < 5).sum())),
        ("review_score outside 1..5", int((~pd.to_numeric(t["order_reviews"]["review_score"]).between(1, 5)).sum())),
        ("orders with >1 review", int(t["order_reviews"]["order_id"].duplicated().sum())),
        ("review_id shared by >1 order (rows)", int(t["order_reviews"].duplicated(subset=["review_id"], keep=False).sum())),
        ("customer_unique_id with >1 customer_id (repeat buyers)",
         int((t["customers"].groupby("customer_unique_id")["customer_id"].nunique() > 1).sum())),
    ]
    return pd.DataFrame(rows, columns=["check", "count"])


def payments_vs_items(t: dict[str, pd.DataFrame]) -> dict:
    items = t["order_items"].assign(total=pd.to_numeric(t["order_items"]["price"]) +
                                    pd.to_numeric(t["order_items"]["freight_value"]))
    it = items.groupby("order_id")["total"].sum()
    pay = t["order_payments"].assign(v=pd.to_numeric(t["order_payments"]["payment_value"])).groupby("order_id")["v"].sum()
    j = pd.concat([it.rename("items_total"), pay.rename("payments_total")], axis=1, join="inner")
    diff = (j["payments_total"] - j["items_total"]).abs()
    return {"orders_compared": int(len(j)), "orders_abs_diff_gt_1BRL": int((diff > 1).sum()),
            "share_within_1BRL_pct": round(100 * (diff <= 1).mean(), 3),
            "items_total_sum": round(float(j["items_total"].sum()), 2),
            "payments_total_sum": round(float(j["payments_total"].sum()), 2)}


def run_profiling() -> dict:
    tables = {name: load_bronze(name) for name in SOURCE_FILES}
    col_prof = pd.concat([column_profile(n, df) for n, df in tables.items()], ignore_index=True)
    dups = pd.DataFrame([duplicate_profile(n, df) for n, df in tables.items()])
    ri = referential_integrity(tables)
    dates = date_consistency(tables["orders"])
    domain = domain_checks(tables)
    recon = payments_vs_items(tables)
    status = tables["orders"]["order_status"].value_counts().rename_axis("order_status").reset_index(name="orders")

    out = REPORTS_DIR / "data_quality"
    out.mkdir(parents=True, exist_ok=True)
    col_prof.to_csv(out / "profiling_columns.csv", index=False)
    dups.to_csv(out / "profiling_duplicates.csv", index=False)
    ri.to_csv(out / "profiling_referential_integrity.csv", index=False)
    dates.to_csv(out / "profiling_date_consistency.csv", index=False)
    domain.to_csv(out / "profiling_domain_checks.csv", index=False)
    summary = {"tables": {n: {"rows": len(df), "columns": df.shape[1] - len(META_COLS)} for n, df in tables.items()},
               "duplicates": dups.to_dict(orient="records"), "order_status": status.to_dict(orient="records"),
               "payments_vs_items": recon}
    write_json(summary, out / "profiling_summary.json")

    md = ["# Data Profiling Report (Bronze layer)", "",
          "Generated by `src/olist/profiling.py` from the Bronze Delta tables. All numbers are computed from the data.", "",
          "## 1. Table sizes", "", df_to_markdown(pd.DataFrame(
              [{"table": n, "rows": len(df), "columns": df.shape[1] - len(META_COLS)} for n, df in tables.items()])), "",
          "## 2. Duplicates", "", df_to_markdown(dups.fillna("")), "",
          "## 3. Order status distribution", "", df_to_markdown(status), "",
          "## 4. Referential integrity", "", df_to_markdown(ri), "",
          "## 5. Date-sequence consistency (orders)", "", df_to_markdown(dates, floatfmt=".4f"), "",
          "## 6. Domain / validity checks", "", df_to_markdown(domain), "",
          "## 7. Payments vs items reconciliation (orders present in both)", "",
          df_to_markdown(pd.DataFrame([recon])), "",
          "## 8. Column profile", "",
          df_to_markdown(col_prof.drop(columns=["example"]).fillna(""), floatfmt=",.3f"), ""]
    (out / "profiling_report.md").write_text("\n".join(md), encoding="utf-8")
    log.info("Profiling complete: %d columns profiled", len(col_prof))
    return {"columns": col_prof, "duplicates": dups, "referential_integrity": ri,
            "date_consistency": dates, "domain": domain, "payments_vs_items": recon, "status": status}
