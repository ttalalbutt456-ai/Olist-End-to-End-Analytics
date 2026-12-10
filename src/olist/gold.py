"""Stage 2D - Gold layer: star schema (constellation with two fact tables).

Grain decisions
* fact_order_items : one row per order line (order_id + order_item_id).  Carries price,
  freight, product, seller.  Additive over every dimension.
* fact_orders      : one row per order.  Carries order-level facts that would be double
  counted at item grain: payment value, delivery timing, late flag, review score.
Both facts share dim_customer and dim_date; dim_product and dim_seller attach to items.

Surrogate keys are dense integers (smaller and faster in VertiPaq than 32-char GUIDs);
natural keys are kept as attributes for traceability.  Unmatched foreign keys map to the
"Unknown" member (key = -1) so referential integrity always holds in the model.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .cleaning import load_silver
from .config import GOLD_DIR, GOLD_PBI_DIR, NON_REVENUE_STATUSES
from .utils import get_logger, utc_now, write_delta

log = get_logger("gold")

UNKNOWN_KEY = -1


def date_key(s: pd.Series) -> pd.Series:
    """Timestamp -> yyyymmdd integer key (nullable)."""
    return pd.to_numeric(s.dt.strftime("%Y%m%d"), errors="coerce").astype("Int64")


def haversine_km(lat1, lng1, lat2, lng2):
    lat1, lng1, lat2, lng2 = map(np.radians, [lat1, lng1, lat2, lng2])
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


# --------------------------------------------------------------------------- dimensions
def build_dim_date(start="2016-01-01", end="2018-12-31") -> pd.DataFrame:
    d = pd.DataFrame({"date": pd.date_range(start, end, freq="D")})
    d["date_key"] = d["date"].dt.strftime("%Y%m%d").astype("int32")
    d["year"] = d["date"].dt.year.astype("int16")
    d["quarter"] = d["date"].dt.quarter.astype("int8")
    d["quarter_label"] = "Q" + d["quarter"].astype(str)
    d["month"] = d["date"].dt.month.astype("int8")
    d["month_name"] = d["date"].dt.month_name()
    d["month_short"] = d["date"].dt.strftime("%b")
    d["year_month"] = d["date"].dt.strftime("%Y-%m")
    d["year_month_key"] = (d["year"].astype(int) * 100 + d["month"].astype(int)).astype("int32")
    d["day_of_month"] = d["date"].dt.day.astype("int8")
    d["day_of_week"] = (d["date"].dt.dayofweek + 1).astype("int8")  # 1 = Monday
    d["day_name"] = d["date"].dt.day_name()
    d["is_weekend"] = d["day_of_week"] >= 6
    d["week_of_year"] = d["date"].dt.isocalendar().week.astype("int8")
    d = d[["date_key", "date", "year", "quarter", "quarter_label", "month", "month_name", "month_short",
           "year_month", "year_month_key", "day_of_month", "day_of_week", "day_name", "is_weekend",
           "week_of_year"]]
    return d


def build_dim_customer(customers: pd.DataFrame, zips: pd.DataFrame) -> pd.DataFrame:
    c = customers.sort_values("customer_id").reset_index(drop=True).copy()
    c.insert(0, "customer_key", np.arange(1, len(c) + 1, dtype="int32"))
    uniq = {u: i for i, u in enumerate(sorted(c["customer_unique_id"].unique()), start=1)}
    c["customer_unique_key"] = c["customer_unique_id"].map(uniq).astype("int32")
    c = c.merge(zips[["zip_code_prefix", "zip_lat", "zip_lng"]], how="left",
                left_on="customer_zip_code_prefix", right_on="zip_code_prefix").drop(columns="zip_code_prefix")
    c = c.rename(columns={"zip_lat": "customer_lat", "zip_lng": "customer_lng"})
    cols = ["customer_key", "customer_id", "customer_unique_id", "customer_unique_key", "customer_zip_code_prefix",
            "customer_city", "customer_state", "customer_region", "customer_lat", "customer_lng"]
    unknown = pd.DataFrame([{"customer_key": UNKNOWN_KEY, "customer_id": "UNKNOWN",
                             "customer_unique_id": "UNKNOWN", "customer_unique_key": UNKNOWN_KEY, "customer_zip_code_prefix": "00000",
                             "customer_city": "unknown", "customer_state": "NA",
                             "customer_region": "Unknown", "customer_lat": np.nan, "customer_lng": np.nan}])
    return pd.concat([unknown, c[cols]], ignore_index=True)


def build_dim_seller(sellers: pd.DataFrame, zips: pd.DataFrame) -> pd.DataFrame:
    s = sellers.sort_values("seller_id").reset_index(drop=True).copy()
    s.insert(0, "seller_key", np.arange(1, len(s) + 1, dtype="int32"))
    s = s.merge(zips[["zip_code_prefix", "zip_lat", "zip_lng"]], how="left",
                left_on="seller_zip_code_prefix", right_on="zip_code_prefix").drop(columns="zip_code_prefix")
    s = s.rename(columns={"zip_lat": "seller_lat", "zip_lng": "seller_lng"})
    cols = ["seller_key", "seller_id", "seller_zip_code_prefix", "seller_city", "seller_state",
            "seller_region", "seller_lat", "seller_lng"]
    unknown = pd.DataFrame([{"seller_key": UNKNOWN_KEY, "seller_id": "UNKNOWN", "seller_zip_code_prefix": "00000",
                             "seller_city": "unknown", "seller_state": "NA", "seller_region": "Unknown",
                             "seller_lat": np.nan, "seller_lng": np.nan}])
    return pd.concat([unknown, s[cols]], ignore_index=True)


def build_dim_product(products: pd.DataFrame) -> pd.DataFrame:
    p = products.sort_values("product_id").reset_index(drop=True).copy()
    p.insert(0, "product_key", np.arange(1, len(p) + 1, dtype="int32"))
    p["product_category"] = p["product_category_name_english"].fillna("unknown")
    p["product_category_pt"] = p["product_category_name"].fillna("desconhecido")
    w = p["product_weight_g"]
    p["weight_band"] = pd.cut(w, bins=[-0.1, 500, 2000, 10000, np.inf],
                              labels=["<=0.5kg", "0.5-2kg", "2-10kg", ">10kg"]).astype(str).replace("nan", "unknown")
    cols = ["product_key", "product_id", "product_category", "product_category_pt", "product_name_length",
            "product_description_length", "product_photos_qty", "product_weight_g", "product_length_cm",
            "product_height_cm", "product_width_cm", "product_volume_cm3", "weight_band"]
    unknown = pd.DataFrame([{"product_key": UNKNOWN_KEY, "product_id": "UNKNOWN", "product_category": "unknown",
                             "product_category_pt": "desconhecido", "weight_band": "unknown"}])
    return pd.concat([unknown, p[cols]], ignore_index=True)


# -------------------------------------------------------------------------------- facts
def _lookup(series: pd.Series, dim: pd.DataFrame, natural: str, key: str) -> pd.Series:
    m = dict(zip(dim[natural], dim[key]))
    return series.map(m).fillna(UNKNOWN_KEY).astype("int32")


def _delivery_bucket(delay: pd.Series, delivered: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Delivery outcome vs promised date, as an ordered category (for diagnostics visuals)."""
    labels = [(-10**6, -8, "Early 8+ days", 1), (-7, -1, "Early 1-7 days", 2), (0, 0, "On promised day", 3),
              (1, 3, "Late 1-3 days", 4), (4, 7, "Late 4-7 days", 5), (8, 14, "Late 8-14 days", 6),
              (15, 10**6, "Late 15+ days", 7)]
    d = delay.astype("float")
    bucket = pd.Series("Not delivered", index=delay.index, dtype="object")
    sort = pd.Series(8, index=delay.index, dtype="int8")
    for lo, hi, lab, k in labels:
        m = delivered & d.between(lo, hi)
        bucket[m], sort[m] = lab, k
    return bucket, sort


def build_fact_orders(orders, items, payments, reviews, dim_customer) -> pd.DataFrame:
    o = orders.copy()
    f = pd.DataFrame({"order_id": o["order_id"]})
    f["customer_key"] = _lookup(o["customer_id"], dim_customer, "customer_id", "customer_key")
    f["customer_unique_key"] = f["customer_key"].map(dim_customer.set_index("customer_key")["customer_unique_key"]).astype("int32")
    f["order_status"] = o["order_status"]
    f["purchase_timestamp"] = o["order_purchase_timestamp"]
    f["purchase_date_key"] = date_key(o["order_purchase_timestamp"])
    f["approved_date_key"] = date_key(o["order_approved_at"])
    f["delivered_date_key"] = date_key(o["order_delivered_customer_date"])
    f["estimated_delivery_date_key"] = date_key(o["order_estimated_delivery_date"])

    it = items.groupby("order_id").agg(item_count=("order_item_id", "size"),
                                       seller_count=("seller_id", "nunique"),
                                       product_count=("product_id", "nunique"),
                                       items_value=("price", "sum"), freight_value=("freight_value", "sum"))
    pay = payments.groupby("order_id").agg(payment_value=("payment_value", "sum"),
                                           payment_installments_max=("payment_installments", "max"),
                                           payment_methods=("payment_type", "nunique"))
    main_type = (payments.sort_values(["order_id", "payment_value"], ascending=[True, False])
                 .drop_duplicates("order_id").set_index("order_id")["payment_type"].rename("payment_type_main"))
    rev = (reviews[reviews["is_latest_review_for_order"]]
           .set_index("order_id")[["review_score", "has_comment"]])
    f = f.join(it, on="order_id").join(pay, on="order_id").join(main_type, on="order_id").join(rev, on="order_id")
    for c in ["item_count", "seller_count", "product_count"]:
        f[c] = f[c].fillna(0).astype("int16")
    for c in ["items_value", "freight_value", "payment_value"]:
        f[c] = f[c].round(2)
    f["order_value"] = (f["items_value"].fillna(0) + f["freight_value"].fillna(0)).round(2)

    purchase = o["order_purchase_timestamp"]
    delivered = o["order_delivered_customer_date"]
    estimated = o["order_estimated_delivery_date"]
    f["is_delivered"] = (o["order_status"] == "delivered") & delivered.notna()
    # Delivery metrics in (fractional) days; computed only where the delivery date exists.
    f["delivery_days"] = ((delivered - purchase).dt.total_seconds() / 86400).round(2)
    f["estimated_delivery_days"] = ((estimated - purchase).dt.total_seconds() / 86400).round(2)
    f["approval_hours"] = ((o["order_approved_at"] - purchase).dt.total_seconds() / 3600).round(2)
    f["carrier_handover_days"] = ((o["order_delivered_carrier_date"] - purchase).dt.total_seconds() / 86400).round(2)
    # Late = delivered on a calendar day after the promised (estimated) delivery date.
    delay = (delivered.dt.normalize() - estimated.dt.normalize()).dt.days
    f["delay_days"] = delay.where(f["is_delivered"]).astype("Int16")
    f["is_late"] = (f["is_delivered"] & (delay > 0)).astype(bool)
    f.loc[~f["is_delivered"], "is_late"] = False
    f["delivery_bucket"], f["delivery_bucket_sort"] = _delivery_bucket(f["delay_days"], f["is_delivered"])
    f["is_revenue_order"] = ~o["order_status"].isin(NON_REVENUE_STATUSES)
    f["has_review"] = f["review_score"].notna()
    f["review_score"] = f["review_score"].astype("Int8")
    f["has_comment"] = f["has_comment"].astype("boolean").fillna(False).astype(bool)
    f["is_negative_review"] = (f["review_score"] <= 2).fillna(False).astype(bool)
    f["dq_date_sequence_issue"] = o["dq_date_sequence_issue"].values
    f = f.sort_values(["purchase_timestamp", "order_id"]).reset_index(drop=True)
    f.insert(0, "order_key", np.arange(1, len(f) + 1, dtype="int32"))
    return f


def build_fact_order_items(items, fact_orders, dim_customer, dim_seller, dim_product) -> pd.DataFrame:
    fo = fact_orders.set_index("order_id")
    i = items.copy()
    f = pd.DataFrame({"order_id": i["order_id"], "order_item_id": i["order_item_id"].astype("int16")})
    f["order_key"] = f["order_id"].map(fo["order_key"]).astype("int32")
    f["customer_key"] = f["order_id"].map(fo["customer_key"]).fillna(UNKNOWN_KEY).astype("int32")
    f["seller_key"] = _lookup(i["seller_id"], dim_seller, "seller_id", "seller_key")
    f["product_key"] = _lookup(i["product_id"], dim_product, "product_id", "product_key")
    f["purchase_date_key"] = f["order_id"].map(fo["purchase_date_key"]).astype("Int64")
    f["shipping_limit_date_key"] = date_key(i["shipping_limit_date"])
    f["price"] = i["price"].round(2)
    f["freight_value"] = i["freight_value"].round(2)
    f["item_total"] = (f["price"] + f["freight_value"]).round(2)
    # Order-level attributes repeated at line grain (degenerate) - for slicing, never summing.
    f["order_status"] = f["order_id"].map(fo["order_status"])
    f["is_revenue_order"] = f["order_id"].map(fo["is_revenue_order"]).astype(bool)
    f["is_delivered"] = f["order_id"].map(fo["is_delivered"]).astype(bool)
    f["is_late"] = f["order_id"].map(fo["is_late"]).astype(bool)
    f["review_score"] = f["order_id"].map(fo["review_score"]).astype("Int8")
    # Seller -> customer distance (km) from zip centroids
    cust = dim_customer.set_index("customer_key")
    sell = dim_seller.set_index("seller_key")
    f["seller_customer_distance_km"] = haversine_km(
        f["seller_key"].map(sell["seller_lat"]).values, f["seller_key"].map(sell["seller_lng"]).values,
        f["customer_key"].map(cust["customer_lat"]).values, f["customer_key"].map(cust["customer_lng"]).values)
    f["seller_customer_distance_km"] = f["seller_customer_distance_km"].round(1)
    f = f.sort_values(["order_key", "order_item_id"]).reset_index(drop=True)
    f.insert(0, "order_item_key", np.arange(1, len(f) + 1, dtype="int32"))
    return f


def build_security_table(dim_customer: pd.DataFrame) -> pd.DataFrame:
    """User -> region mapping used by the dynamic RLS role.  Test identities only (no real people)."""
    rows = [{"user_principal_name": f"manager.{r.lower().replace('-', '')}@olist-demo.example", "region": r}
            for r in ["North", "Northeast", "Central-West", "Southeast", "South"]]
    rows.append({"user_principal_name": "director.national@olist-demo.example", "region": "ALL"})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------------ runner
def run_gold() -> dict[str, pd.DataFrame]:
    log.info("Building Gold star schema")
    customers, sellers = load_silver("customers"), load_silver("sellers")
    products, zips = load_silver("products"), load_silver("zip_centroids")
    orders, items = load_silver("orders"), load_silver("order_items")
    payments, reviews = load_silver("order_payments"), load_silver("order_reviews")

    dim_date = build_dim_date()
    dim_customer = build_dim_customer(customers, zips)
    dim_seller = build_dim_seller(sellers, zips)
    dim_product = build_dim_product(products)
    fact_orders = build_fact_orders(orders, items, payments, reviews, dim_customer)
    fact_items = build_fact_order_items(items, fact_orders, dim_customer, dim_seller, dim_product)
    security = build_security_table(dim_customer)

    gold = {"dim_date": dim_date, "dim_customer": dim_customer, "dim_seller": dim_seller,
            "dim_product": dim_product, "fact_orders": fact_orders, "fact_order_items": fact_items,
            "security_user_region": security}
    GOLD_PBI_DIR.mkdir(parents=True, exist_ok=True)
    stamp = utc_now()
    for name, df in gold.items():
        write_delta(df, GOLD_DIR / name, mode="overwrite")
        # Single-file parquet snapshot for Power BI Desktop (Import mode, local fallback)
        df.to_parquet(GOLD_PBI_DIR / f"{name}.parquet", index=False,
                      coerce_timestamps="ms", allow_truncated_timestamps=True)
        log.info("gold_%s: %d rows x %d cols", name, len(df), df.shape[1])
    (GOLD_DIR / "_gold_build.txt").write_text(f"built_at={stamp}\n", encoding="utf-8")
    return gold
