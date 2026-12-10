"""Stage 2B - Data quality validation with Great Expectations (GX Core 1.x).

One expectation suite per table for the Silver and Gold layers.  Referential-integrity
rules are expressed through a *validation view*: the table plus boolean columns such as
`_ri_order_exists`, which GX then validates (`expect ... to be in set [True]`).  This keeps
suites small (no 100k-value sets serialised into JSON) while every rule still runs inside GX.

Results are written to reports/data_quality/ and GX Data Docs (HTML) are built under
gx/uncommitted/data_docs and copied into evidence/data_quality/.
"""
from __future__ import annotations

import os
import shutil

import pandas as pd

from .config import (EVIDENCE_DIR, ORDER_STATUSES, PAYMENT_TYPES, PROJECT_ROOT, REPORTS_DIR,
                     STATE_TO_REGION)
from .utils import df_to_markdown, get_logger, utc_now, write_json

log = get_logger("quality")

UFS = sorted(STATE_TO_REGION)


def _gx():
    # Privacy: GX Core sends anonymous usage events to its vendor by default - switched off before import.
    os.environ["GX_ANALYTICS_ENABLED"] = "False"
    import great_expectations as gx
    import great_expectations.expectations as gxe
    return gx, gxe


# ------------------------------------------------------------------ expectation builders
def silver_suites(s: dict[str, pd.DataFrame]) -> dict[str, tuple[pd.DataFrame, list]]:
    gx, E = _gx()
    order_ids = set(s["orders"]["order_id"])
    product_ids = set(s["products"]["product_id"])
    seller_ids = set(s["sellers"]["seller_id"])
    customer_ids = set(s["customers"]["customer_id"])
    zip_prefixes = set(s["zip_centroids"]["zip_code_prefix"])

    orders = s["orders"].assign(_ri_customer_exists=lambda d: d["customer_id"].isin(customer_ids))
    items = s["order_items"].assign(_ri_order_exists=lambda d: d["order_id"].isin(order_ids),
                                    _ri_product_exists=lambda d: d["product_id"].isin(product_ids),
                                    _ri_seller_exists=lambda d: d["seller_id"].isin(seller_ids))
    pays = s["order_payments"].assign(_ri_order_exists=lambda d: d["order_id"].isin(order_ids))
    revs = s["order_reviews"].assign(_ri_order_exists=lambda d: d["order_id"].isin(order_ids))
    prods = s["products"].assign(
        _translated_when_categorised=lambda d: d["product_category_name"].isna() | d["product_category_name_english"].notna())
    custs = s["customers"].assign(_zip_geolocated=lambda d: d["customer_zip_code_prefix"].isin(zip_prefixes))
    sells = s["sellers"].assign(_zip_geolocated=lambda d: d["seller_zip_code_prefix"].isin(zip_prefixes))

    nn = lambda c, **k: E.ExpectColumnValuesToNotBeNull(column=c, **k)
    uq = lambda c: E.ExpectColumnValuesToBeUnique(column=c)
    true = lambda c, mostly=1.0: E.ExpectColumnValuesToBeInSet(column=c, value_set=[True], mostly=mostly)
    zip_re = lambda c: E.ExpectColumnValuesToMatchRegex(column=c, regex=r"^\d{5}$")

    return {
        "silver_customers": (custs, [
            E.ExpectTableRowCountToBeBetween(min_value=1),
            nn("customer_id"), uq("customer_id"), nn("customer_unique_id"),
            zip_re("customer_zip_code_prefix"),
            E.ExpectColumnValuesToBeInSet(column="customer_state", value_set=UFS),
            nn("customer_region"),
            true("_zip_geolocated", mostly=0.99),
        ]),
        "silver_sellers": (sells, [
            nn("seller_id"), uq("seller_id"), zip_re("seller_zip_code_prefix"),
            E.ExpectColumnValuesToBeInSet(column="seller_state", value_set=UFS),
            true("_zip_geolocated", mostly=0.99),
        ]),
        "silver_orders": (orders, [
            nn("order_id"), uq("order_id"), nn("customer_id"), uq("customer_id"),
            E.ExpectColumnValuesToBeInSet(column="order_status", value_set=ORDER_STATUSES),
            nn("order_purchase_timestamp"), nn("order_estimated_delivery_date"),
            true("_ri_customer_exists"),
            E.ExpectColumnPairValuesAToBeGreaterThanB(column_A="order_approved_at", column_B="order_purchase_timestamp",
                                                      or_equal=True, ignore_row_if="either_value_is_missing"),
            E.ExpectColumnPairValuesAToBeGreaterThanB(column_A="order_delivered_customer_date",
                                                      column_B="order_purchase_timestamp", or_equal=True,
                                                      ignore_row_if="either_value_is_missing"),
            # Known source issue: carrier hand-over recorded before approval for a small share.
            E.ExpectColumnPairValuesAToBeGreaterThanB(column_A="order_delivered_carrier_date",
                                                      column_B="order_purchase_timestamp", or_equal=True,
                                                      ignore_row_if="either_value_is_missing", mostly=0.999),
            E.ExpectColumnPairValuesAToBeGreaterThanB(column_A="order_estimated_delivery_date",
                                                      column_B="order_purchase_timestamp", or_equal=True),
        ]),
        "silver_order_items": (items, [
            E.ExpectCompoundColumnsToBeUnique(column_list=["order_id", "order_item_id"]),
            nn("product_id"), nn("seller_id"),
            E.ExpectColumnValuesToBeBetween(column="order_item_id", min_value=1, max_value=50),
            E.ExpectColumnValuesToBeBetween(column="price", min_value=0.01, max_value=10000),
            E.ExpectColumnValuesToBeBetween(column="freight_value", min_value=0, max_value=1000),
            nn("shipping_limit_date"),
            true("_ri_order_exists"), true("_ri_product_exists"), true("_ri_seller_exists"),
        ]),
        "silver_order_payments": (pays, [
            E.ExpectCompoundColumnsToBeUnique(column_list=["order_id", "payment_sequential"]),
            E.ExpectColumnValuesToBeInSet(column="payment_type", value_set=PAYMENT_TYPES),
            E.ExpectColumnValuesToBeBetween(column="payment_value", min_value=0, max_value=15000),
            E.ExpectColumnValuesToBeBetween(column="payment_installments", min_value=1, max_value=24, mostly=0.999),
            true("_ri_order_exists"),
        ]),
        "silver_order_reviews": (revs, [
            nn("review_id"), E.ExpectCompoundColumnsToBeUnique(column_list=["review_id", "order_id"]),
            E.ExpectColumnValuesToBeInSet(column="review_score", value_set=[1, 2, 3, 4, 5]),
            nn("review_creation_date"),
            E.ExpectColumnPairValuesAToBeGreaterThanB(column_A="review_answer_timestamp",
                                                      column_B="review_creation_date", or_equal=True),
            true("_ri_order_exists"),
            # An order should normally have one review: tolerate the small known exception share.
            E.ExpectColumnValuesToBeUnique(column="order_id", mostly=0.99),
        ]),
        "silver_products": (prods, [
            nn("product_id"), uq("product_id"),
            E.ExpectColumnValuesToNotBeNull(column="product_category_name", mostly=0.98),
            true("_translated_when_categorised"),
            E.ExpectColumnValuesToBeBetween(column="product_weight_g", min_value=0, max_value=50000),
            E.ExpectColumnValuesToBeBetween(column="product_length_cm", min_value=1, max_value=200),
            E.ExpectColumnValuesToBeBetween(column="product_photos_qty", min_value=1, max_value=30),
        ]),
        "silver_geolocation": (s["geolocation"], [
            zip_re("geolocation_zip_code_prefix"),
            E.ExpectColumnValuesToBeBetween(column="geolocation_lat", min_value=-34.0, max_value=5.5, mostly=0.999),
            E.ExpectColumnValuesToBeBetween(column="geolocation_lng", min_value=-74.5, max_value=-28.5, mostly=0.999),
            E.ExpectColumnValuesToBeInSet(column="geolocation_state", value_set=UFS),
        ]),
        "silver_category_translation": (s["category_translation"], [
            uq("product_category_name"), nn("product_category_name_english"),
        ]),
    }


def gold_suites(g: dict[str, pd.DataFrame], silver_counts: dict[str, int]) -> dict[str, tuple[pd.DataFrame, list]]:
    gx, E = _gx()
    ck = set(g["dim_customer"]["customer_key"])
    sk = set(g["dim_seller"]["seller_key"])
    pk = set(g["dim_product"]["product_key"])
    dk = set(g["dim_date"]["date_key"])
    fo = g["fact_orders"].assign(
        _fk_customer_in_dim=lambda d: d["customer_key"].isin(ck),
        _fk_purchase_date_in_dim=lambda d: d["purchase_date_key"].isin(dk),
        _fk_delivered_date_in_dim=lambda d: d["delivered_date_key"].isna() | d["delivered_date_key"].isin(dk),
        _late_implies_delivered=lambda d: ~d["is_late"] | d["is_delivered"])
    fi = g["fact_order_items"].assign(
        _fk_customer_in_dim=lambda d: d["customer_key"].isin(ck),
        _fk_seller_in_dim=lambda d: d["seller_key"].isin(sk),
        _fk_product_in_dim=lambda d: d["product_key"].isin(pk),
        _fk_date_in_dim=lambda d: d["purchase_date_key"].isin(dk),
        _total_equals_price_plus_freight=lambda d: (d["item_total"] - d["price"] - d["freight_value"]).abs() < 0.011)
    true = lambda c: E.ExpectColumnValuesToBeInSet(column=c, value_set=[True])
    uq = lambda c: E.ExpectColumnValuesToBeUnique(column=c)
    nn = lambda c: E.ExpectColumnValuesToNotBeNull(column=c)
    return {
        "gold_dim_date": (g["dim_date"], [uq("date_key"), nn("date_key"),
                                          E.ExpectTableRowCountToEqual(value=1096)]),
        "gold_dim_customer": (g["dim_customer"], [uq("customer_key"), uq("customer_id"), nn("customer_region"),
                                                  E.ExpectColumnValuesToBeInSet(column="customer_region", value_set=[
                                                      "North", "Northeast", "Central-West", "Southeast", "South", "Unknown"]),
                                                  E.ExpectTableRowCountToEqual(value=silver_counts["customers"] + 1)]),
        "gold_dim_seller": (g["dim_seller"], [uq("seller_key"), uq("seller_id"),
                                              E.ExpectTableRowCountToEqual(value=silver_counts["sellers"] + 1)]),
        "gold_dim_product": (g["dim_product"], [uq("product_key"), uq("product_id"), nn("product_category"),
                                                E.ExpectTableRowCountToEqual(value=silver_counts["products"] + 1)]),
        "gold_fact_orders": (fo, [
            uq("order_key"), uq("order_id"), E.ExpectTableRowCountToEqual(value=silver_counts["orders"]),
            true("_fk_customer_in_dim"), true("_fk_purchase_date_in_dim"), true("_fk_delivered_date_in_dim"),
            true("_late_implies_delivered"),
            E.ExpectColumnValuesToBeBetween(column="customer_key", min_value=1),  # no Unknown member needed
            E.ExpectColumnValuesToBeBetween(column="review_score", min_value=1, max_value=5),
            E.ExpectColumnValuesToBeBetween(column="payment_value", min_value=0),
            E.ExpectColumnValuesToBeBetween(column="delivery_days", min_value=0, max_value=365),
        ]),
        "gold_fact_order_items": (fi, [
            uq("order_item_key"), E.ExpectCompoundColumnsToBeUnique(column_list=["order_id", "order_item_id"]),
            E.ExpectTableRowCountToEqual(value=silver_counts["order_items"]),
            true("_fk_customer_in_dim"), true("_fk_seller_in_dim"), true("_fk_product_in_dim"), true("_fk_date_in_dim"),
            true("_total_equals_price_plus_freight"),
            E.ExpectColumnValuesToBeBetween(column="seller_key", min_value=1),
            E.ExpectColumnValuesToBeBetween(column="product_key", min_value=1),
            E.ExpectColumnValuesToBeBetween(column="price", min_value=0.01),
        ]),
    }


# ------------------------------------------------------------------------------ runner
def run_suites(suites: dict[str, tuple[pd.DataFrame, list]], layer: str) -> pd.DataFrame:
    gx, _ = _gx()
    context = gx.get_context(mode="file", project_root_dir=str(PROJECT_ROOT))
    context.variables.analytics_enabled = False
    context.variables.progress_bars = {"globally": False}
    context.variables.save()
    ds = context.data_sources.add_or_update_pandas(name=f"olist_{layer}")
    rows = []
    for name, (df, expectations) in suites.items():
        try:
            asset = ds.get_asset(name)
        except Exception:
            asset = ds.add_dataframe_asset(name=name)
        try:
            bd = asset.get_batch_definition(f"{name}_whole")
        except Exception:
            bd = asset.add_batch_definition_whole_dataframe(f"{name}_whole")
        suite = context.suites.add_or_update(gx.ExpectationSuite(name=f"{name}_suite", expectations=expectations))
        vd = context.validation_definitions.add_or_update(
            gx.ValidationDefinition(name=f"{name}_vd", data=bd, suite=suite))
        cp = context.checkpoints.add_or_update(gx.Checkpoint(
            name=f"{name}_checkpoint", validation_definitions=[vd],
            actions=[gx.checkpoint.UpdateDataDocsAction(name="update_data_docs")],
            result_format={"result_format": "SUMMARY"}))
        res = cp.run(batch_parameters={"dataframe": df})
        for vres in res.run_results.values():
            for r in vres.results:
                cfg = r.expectation_config
                kw = {k: v for k, v in cfg.kwargs.items() if k not in ("batch_id",)}
                rr = r.result or {}
                rows.append({"layer": layer, "suite": name, "expectation": cfg.type,
                             "column": kw.get("column") or kw.get("column_list") or
                             (f"{kw.get('column_A')} >= {kw.get('column_B')}" if "column_A" in kw else ""),
                             "kwargs": {k: v for k, v in kw.items() if k not in ("column", "column_list", "column_A", "column_B")},
                             "success": bool(r.success), "element_count": rr.get("element_count"),
                             "unexpected_count": rr.get("unexpected_count"),
                             "unexpected_percent": (round(rr["unexpected_percent"], 4)
                                                    if rr.get("unexpected_percent") is not None else None),
                             "observed_value": rr.get("observed_value")})
        log.info("%s: %s", name, "PASSED" if res.success else "FAILED")
    return pd.DataFrame(rows)


def run_quality(silver: dict[str, pd.DataFrame], gold: dict[str, pd.DataFrame] | None = None) -> pd.DataFrame:
    results = [run_suites(silver_suites(silver), "silver")]
    if gold is not None:
        counts = {k: len(silver[k]) for k in ["customers", "sellers", "products", "orders", "order_items"]}
        results.append(run_suites(gold_suites(gold, counts), "gold"))
    res = pd.concat(results, ignore_index=True)
    out = REPORTS_DIR / "data_quality"
    out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "gx_validation_results.csv", index=False)
    summary = (res.groupby(["layer", "suite"])
               .agg(expectations=("success", "size"), passed=("success", "sum"))
               .reset_index())
    summary["failed"] = summary["expectations"] - summary["passed"]
    write_json({"generated_at": utc_now(), "total_expectations": int(len(res)),
                "passed": int(res["success"].sum()), "failed": int((~res["success"]).sum()),
                "by_suite": summary.to_dict(orient="records")}, out / "gx_validation_summary.json")
    md = ["# Great Expectations validation results", "", f"Generated: {utc_now()}", "",
          f"Total expectations: **{len(res)}**, passed: **{int(res['success'].sum())}**, "
          f"failed: **{int((~res['success']).sum())}**", "", "## Summary by suite", "",
          df_to_markdown(summary), "", "## Detail", "",
          df_to_markdown(res.drop(columns=["kwargs", "observed_value"]).fillna(""), floatfmt=".4f")]
    (out / "gx_validation_results.md").write_text("\n".join(md), encoding="utf-8")
    docs = PROJECT_ROOT / "gx" / "uncommitted" / "data_docs" / "local_site"
    if docs.exists():
        dest = EVIDENCE_DIR / "data_quality" / "gx_data_docs"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(docs, dest)
    return res
