"""Generate documentation/data_dictionary.md from the actual Gold tables.

Types, row counts, null percentages and distinct counts are read from the Delta tables; only the
business descriptions below are written by hand.  A column without a description is listed as
"(undocumented)" so gaps are visible instead of hidden.
"""
from __future__ import annotations

import pandas as pd

from .config import DOCS_DIR, GOLD_DIR, SILVER_DIR
from .utils import read_delta

TABLE_DOC = {
    "fact_orders": "One row per order (all statuses). Order-level money, delivery timing and review facts.",
    "fact_order_items": "One row per order line (order_id + order_item_id). Price and freight per item.",
    "dim_customer": "One row per customer_id (Olist creates a new customer_id per order); customer_unique_key identifies the person. Row -1 = Unknown.",
    "dim_seller": "One row per seller. Row -1 = Unknown.",
    "dim_product": "One row per product with English category. Row -1 = Unknown.",
    "dim_date": "Calendar 2016-01-01 .. 2018-12-31 (marked as date table in Power BI).",
    "security_user_region": "Demo user -> region mapping for the dynamic RLS role (test identities on the reserved .example domain).",
}

COL_DOC = {
    # keys
    "order_key": "Surrogate key of the order (int).", "order_item_key": "Surrogate key of the order line.",
    "customer_key": "FK/PK to dim_customer (surrogate int).", "seller_key": "FK/PK to dim_seller.",
    "product_key": "FK/PK to dim_product.", "date_key": "yyyymmdd integer key.",
    "customer_unique_key": "Surrogate key of customer_unique_id (the person; used for repeat-customer measures).",
    "purchase_date_key": "Purchase date (yyyymmdd) - active relationship to dim_date.",
    "approved_date_key": "Payment approval date (yyyymmdd).",
    "delivered_date_key": "Customer delivery date (yyyymmdd) - inactive relationship to dim_date (USERELATIONSHIP).",
    "estimated_delivery_date_key": "Promised delivery date shown to the customer (yyyymmdd).",
    "shipping_limit_date_key": "Seller hand-over deadline (yyyymmdd).",
    # natural ids
    "order_id": "Olist order id (natural key, 32-char hex).", "order_item_id": "Line number within the order (1..n).",
    "customer_id": "Olist customer id (one per order).", "customer_unique_id": "Olist id of the person across orders.",
    "seller_id": "Olist seller id.", "product_id": "Olist product id.",
    # order facts
    "order_status": "Final order status (delivered, shipped, canceled, unavailable, invoiced, processing, created, approved).",
    "purchase_timestamp": "Order purchase timestamp (local time, as in source).",
    "item_count": "Number of order lines.", "seller_count": "Distinct sellers in the order.",
    "product_count": "Distinct products in the order.",
    "items_value": "Sum of item prices (BRL).", "freight_value": "Freight charged (BRL; order total in fact_orders, per line in fact_order_items).",
    "payment_value": "Sum of all payments for the order (BRL; includes installment interest).",
    "payment_installments_max": "Largest number of installments used.", "payment_methods": "Distinct payment types used.",
    "payment_type_main": "Payment type carrying the largest amount.",
    "review_score": "Latest review score 1-5 (null if no review).", "has_comment": "Review contains a free-text comment.",
    "order_value": "items_value + freight_value (BRL) - the GMV definition used in all measures.",
    "is_delivered": "Status 'delivered' and a customer delivery date exists.",
    "delivery_days": "Purchase -> customer delivery, fractional days.",
    "estimated_delivery_days": "Purchase -> promised date, fractional days.",
    "approval_hours": "Purchase -> payment approval, hours.",
    "carrier_handover_days": "Purchase -> carrier hand-over, fractional days.",
    "delay_days": "Delivery calendar date minus promised calendar date (days; >0 = late). Delivered orders only.",
    "is_late": "Delivered on a calendar day after the promised date (the ML target and the stats grouping).",
    "delivery_bucket": "Delivery outcome vs promise (Early 8+ days ... Late 15+ days, Not delivered).",
    "delivery_bucket_sort": "Sort order for delivery_bucket.",
    "is_revenue_order": "False for canceled/unavailable orders (excluded from revenue measures).",
    "has_review": "Order has at least one review.", "is_negative_review": "Latest review score <= 2.",
    "dq_date_sequence_issue": "Data-quality flag: timestamps out of sequence (e.g. delivered before carrier hand-over). Kept, not altered.",
    # items
    "price": "Item price (BRL).", "item_total": "price + freight_value (BRL).",
    "seller_customer_distance_km": "Great-circle distance between seller and customer zip centroids (km).",
    # customer / seller
    "customer_zip_code_prefix": "First 5 digits of the customer's zip, kept as text (leading zeros preserved).",
    "customer_city": "City (lower case, accents removed).", "customer_state": "Brazilian state (UF).",
    "customer_region": "IBGE macro-region derived from state - the RLS column.",
    "customer_lat": "Median latitude of the zip prefix (geolocation table).", "customer_lng": "Median longitude of the zip prefix.",
    "seller_zip_code_prefix": "First 5 digits of the seller's zip.", "seller_city": "City (normalised).",
    "seller_state": "Seller state (UF).", "seller_region": "IBGE macro-region of the seller.",
    "seller_lat": "Median latitude of the seller zip prefix.", "seller_lng": "Median longitude of the seller zip prefix.",
    # product
    "product_category": "English category (official translation + 2 documented manual translations; 'unknown' if missing).",
    "product_category_pt": "Original Portuguese category.", "product_name_length": "Characters in product name (source typo 'lenght' fixed).",
    "product_description_length": "Characters in description.", "product_photos_qty": "Number of photos.",
    "product_weight_g": "Weight (g).", "product_length_cm": "Length (cm).", "product_height_cm": "Height (cm).",
    "product_width_cm": "Width (cm).", "product_volume_cm3": "length x height x width (cm3).",
    "weight_band": "Weight class (<=0.5kg, 0.5-2kg, 2-10kg, >10kg, unknown).",
    # date
    "date": "Calendar date.", "year": "Year.", "quarter": "Quarter number.", "quarter_label": "Q1..Q4.",
    "month": "Month number.", "month_name": "Month name.", "month_short": "Jan..Dec.", "year_month": "yyyy-mm label.",
    "year_month_key": "yyyymm integer (sort key for year_month).", "day_of_month": "Day of month.",
    "day_of_week": "1 = Monday .. 7 = Sunday.", "day_name": "Weekday name.", "is_weekend": "Saturday or Sunday.",
    "week_of_year": "ISO week number.",
    # security
    "user_principal_name": "Demo sign-in name (test identity).", "region": "Region the user may see ('ALL' = national).",
}


def _profile(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c in df.columns:
        s = df[c]
        rows.append({"column": c, "type": str(s.dtype), "null_%": round(100 * s.isna().mean(), 2),
                     "distinct": int(s.nunique(dropna=True)), "description": COL_DOC.get(c, "(undocumented)")})
    return pd.DataFrame(rows)


def build() -> str:
    out = ["# Data dictionary", "",
           "Generated by `src/olist/data_dictionary.py` from the Gold Delta tables (types, null %, distinct counts are "
           "measured, descriptions are hand-written).  Silver tables keep the source column names (see "
           "`reports/data_quality/profiling_report.md`) plus `dq_*` quality flags described in "
           "`documentation/data_quality_report.md`.", ""]
    for t, doc in TABLE_DOC.items():
        df = read_delta(GOLD_DIR / t)
        out += [f"## {t}", "", f"{doc}  Rows: **{len(df):,}**.", "",
                "| Column | Type | Null % | Distinct | Description |", "|---|---|---:|---:|---|"]
        for r in _profile(df).itertuples():
            out.append(f"| `{r.column}` | {r.type} | {r._3:.2f} | {r.distinct:,} | {r.description} |")
        out.append("")
    silver_flags = []
    for t in ["orders", "order_items", "order_payments", "products", "customers", "sellers", "geolocation"]:
        df = read_delta(SILVER_DIR / t)
        for c in [c for c in df.columns if c.startswith("dq_")]:
            silver_flags.append(f"| silver_{t} | `{c}` | {int(df[c].sum()):,} |")
    out += ["## Silver data-quality flags (rows flagged, measured)", "", "| Table | Flag | Rows flagged |", "|---|---|---:|",
            *silver_flags, ""]
    text = "\n".join(out)
    (DOCS_DIR / "data_dictionary.md").write_text(text, encoding="utf-8")
    return text


if __name__ == "__main__":
    build()
