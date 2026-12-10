"""Stage 2C - Silver layer: typed, standardised, de-duplicated, quality-flagged tables.

Principles
* Bronze is never modified; Silver is fully rebuilt from Bronze (idempotent).
* When the same business key arrives in several batches (late data drop), the record
  from the most recent batch wins ("latest batch wins" upsert semantics).
* Values are not invented.  Problems the data cannot resolve are kept and *flagged*
  (dq_* columns) so that downstream consumers can decide how to treat them.
"""
from __future__ import annotations

import unicodedata

import numpy as np
import pandas as pd

from .config import (BRAZIL_LAT, BRAZIL_LNG, BRONZE_DIR, SILVER_DIR, SOURCE_FILES,
                     STATE_TO_REGION)
from .utils import get_logger, read_delta, utc_now, write_delta

log = get_logger("cleaning")

TS_FMT = "%Y-%m-%d %H:%M:%S"

# The translation file lacks two categories that do occur in products.  These two
# English labels are a documented manual mapping (see documentation/data_dictionary.md).
MANUAL_CATEGORY_TRANSLATIONS = {
    "pc_gamer": "pc_gamer",
    "portateis_cozinha_e_preparadores_de_alimentos": "portable_kitchen_food_preparers",
}


# ----------------------------------------------------------------------------- helpers
def strip_accents(s: pd.Series) -> pd.Series:
    def _f(x):
        if not isinstance(x, str):
            return x
        return "".join(ch for ch in unicodedata.normalize("NFKD", x) if not unicodedata.combining(ch))
    return s.map(_f)


def norm_city(s: pd.Series) -> pd.Series:
    return strip_accents(s.str.strip().str.lower()).str.replace(r"\s+", " ", regex=True)


def pad_zip(s: pd.Series) -> pd.Series:
    """Zip prefixes are 5-character codes.  Bronze keeps them as text, so leading zeros survive (profiling: 0 short
    codes in this extract); padding guards against a later file that was saved through a numeric tool."""
    return s.str.strip().str.zfill(5)


def to_ts(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, format=TS_FMT, errors="coerce")


def latest_batch_dedup(df: pd.DataFrame, key: list[str]) -> pd.DataFrame:
    """Keep one row per business key, preferring the most recently ingested batch."""
    df = df.sort_values(["_ingested_at", "_source_row"], kind="mergesort")
    return df.drop_duplicates(subset=key, keep="last")


def load_bronze(table: str) -> pd.DataFrame:
    return read_delta(BRONZE_DIR / table)


def _finish(df: pd.DataFrame, keep_lineage: bool = True) -> pd.DataFrame:
    drop = ["_source_file", "_source_row", "_ingested_at"]
    df = df.drop(columns=[c for c in drop if c in df.columns])
    if not keep_lineage and "_batch_id" in df:
        df = df.drop(columns=["_batch_id"])
    df["_silver_loaded_at"] = utc_now()
    return df.reset_index(drop=True)


# ----------------------------------------------------------------------- table cleaners
def clean_customers(b: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["customer_id"]).copy()
    df["customer_zip_code_prefix"] = pad_zip(df["customer_zip_code_prefix"])
    df["customer_city"] = norm_city(df["customer_city"])
    df["customer_state"] = df["customer_state"].str.strip().str.upper()
    df["customer_region"] = df["customer_state"].map(STATE_TO_REGION)
    df["dq_invalid_state"] = df["customer_region"].isna()
    return _finish(df)


def clean_sellers(b: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["seller_id"]).copy()
    df["seller_zip_code_prefix"] = pad_zip(df["seller_zip_code_prefix"])
    df["seller_city"] = norm_city(df["seller_city"])
    df["seller_state"] = df["seller_state"].str.strip().str.upper()
    df["seller_region"] = df["seller_state"].map(STATE_TO_REGION)
    df["dq_invalid_state"] = df["seller_region"].isna()
    return _finish(df)


def clean_geolocation(b: pd.DataFrame) -> pd.DataFrame:
    df = b.copy()
    df["geolocation_zip_code_prefix"] = pad_zip(df["geolocation_zip_code_prefix"])
    df["geolocation_lat"] = pd.to_numeric(df["geolocation_lat"], errors="coerce")
    df["geolocation_lng"] = pd.to_numeric(df["geolocation_lng"], errors="coerce")
    df["geolocation_city"] = norm_city(df["geolocation_city"])
    df["geolocation_state"] = df["geolocation_state"].str.strip().str.upper()
    biz = ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng",
           "geolocation_city", "geolocation_state"]
    before = len(df)
    df = df.drop_duplicates(subset=biz, keep="last")
    log.info("geolocation: removed %d exact duplicate points", before - len(df))
    df["dq_outside_brazil"] = ~(df["geolocation_lat"].between(*BRAZIL_LAT) &
                                df["geolocation_lng"].between(*BRAZIL_LNG))
    return _finish(df, keep_lineage=False)


def build_zip_centroids(geo: pd.DataFrame) -> pd.DataFrame:
    """One reference point per zip prefix (median of valid points) for distance features."""
    valid = geo[~geo["dq_outside_brazil"]]
    agg = (valid.groupby("geolocation_zip_code_prefix")
           .agg(zip_lat=("geolocation_lat", "median"), zip_lng=("geolocation_lng", "median"),
                zip_points=("geolocation_lat", "size"),
                zip_state=("geolocation_state", lambda s: s.mode().iat[0]))
           .reset_index().rename(columns={"geolocation_zip_code_prefix": "zip_code_prefix"}))
    agg["_silver_loaded_at"] = utc_now()
    return agg


def clean_orders(b: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["order_id"]).copy()
    df["order_status"] = df["order_status"].str.strip().str.lower()
    for c in ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
              "order_delivered_customer_date", "order_estimated_delivery_date"]:
        df[c] = to_ts(df[c])
    p, a = df["order_purchase_timestamp"], df["order_approved_at"]
    c, d, e = (df["order_delivered_carrier_date"], df["order_delivered_customer_date"],
               df["order_estimated_delivery_date"])
    # Quality flags (values are NOT altered)
    df["dq_delivered_without_date"] = (df["order_status"] == "delivered") & d.isna()
    df["dq_carrier_before_purchase"] = c < p
    df["dq_carrier_before_approval"] = c < a
    df["dq_delivered_before_carrier"] = d < c
    df["dq_date_sequence_issue"] = (df["dq_carrier_before_purchase"] | df["dq_delivered_before_carrier"]
                                    | (d < p) | (a < p))
    return _finish(df)


def clean_order_items(b: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["order_id", "order_item_id"]).copy()
    df["order_item_id"] = pd.to_numeric(df["order_item_id"]).astype("int32")
    df["price"] = pd.to_numeric(df["price"]).round(2)
    df["freight_value"] = pd.to_numeric(df["freight_value"]).round(2)
    df["shipping_limit_date"] = to_ts(df["shipping_limit_date"])
    df["dq_zero_freight"] = df["freight_value"] == 0
    return _finish(df)


def clean_order_payments(b: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["order_id", "payment_sequential"]).copy()
    df["payment_sequential"] = pd.to_numeric(df["payment_sequential"]).astype("int32")
    df["payment_installments"] = pd.to_numeric(df["payment_installments"]).astype("int32")
    df["payment_value"] = pd.to_numeric(df["payment_value"]).round(2)
    df["payment_type"] = df["payment_type"].str.strip().str.lower()
    df["dq_zero_installments"] = df["payment_installments"] == 0
    df["dq_undefined_type"] = df["payment_type"] == "not_defined"
    return _finish(df)


def clean_order_reviews(b: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["review_id", "order_id"]).copy()
    df["review_score"] = pd.to_numeric(df["review_score"]).astype("int8")
    df["review_creation_date"] = to_ts(df["review_creation_date"])
    df["review_answer_timestamp"] = to_ts(df["review_answer_timestamp"])
    for c in ["review_comment_title", "review_comment_message"]:
        df[c] = df[c].str.replace(r"\s+", " ", regex=True).str.strip().replace("", np.nan)
    df["has_comment"] = df["review_comment_message"].notna()
    # Some orders received more than one review: rank so Gold can use the latest one.
    df = df.sort_values(["order_id", "review_answer_timestamp", "review_creation_date"])
    df["review_rank_desc"] = df.groupby("order_id").cumcount(ascending=False) + 1
    df["is_latest_review_for_order"] = df["review_rank_desc"] == 1
    return _finish(df)


def clean_products(b: pd.DataFrame, translation: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["product_id"]).copy()
    df = df.rename(columns={"product_name_lenght": "product_name_length",
                            "product_description_lenght": "product_description_length"})
    num = ["product_name_length", "product_description_length", "product_photos_qty",
           "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["product_category_name"] = df["product_category_name"].str.strip().str.lower()
    tmap = dict(zip(translation["product_category_name"], translation["product_category_name_english"]))
    df["product_category_name_english"] = df["product_category_name"].map(tmap)
    manual = df["product_category_name_english"].isna() & df["product_category_name"].isin(MANUAL_CATEGORY_TRANSLATIONS)
    df.loc[manual, "product_category_name_english"] = df.loc[manual, "product_category_name"].map(MANUAL_CATEGORY_TRANSLATIONS)
    df["dq_missing_category"] = df["product_category_name"].isna()
    df["dq_missing_dimensions"] = df[["product_weight_g", "product_length_cm", "product_height_cm",
                                      "product_width_cm"]].isna().any(axis=1)
    df["dq_zero_weight"] = df["product_weight_g"] == 0
    df["product_volume_cm3"] = df["product_length_cm"] * df["product_height_cm"] * df["product_width_cm"]
    return _finish(df)


def clean_category_translation(b: pd.DataFrame) -> pd.DataFrame:
    df = latest_batch_dedup(b, ["product_category_name"]).copy()
    df["product_category_name"] = df["product_category_name"].str.strip().str.lower()
    df["product_category_name_english"] = df["product_category_name_english"].str.strip().str.lower()
    return _finish(df)


# ------------------------------------------------------------------------------ runner
def run_cleaning() -> dict[str, pd.DataFrame]:
    log.info("Building Silver layer from Bronze")
    translation = clean_category_translation(load_bronze("category_translation"))
    geo = clean_geolocation(load_bronze("geolocation"))
    silver = {
        "customers": clean_customers(load_bronze("customers")),
        "sellers": clean_sellers(load_bronze("sellers")),
        "geolocation": geo,
        "zip_centroids": build_zip_centroids(geo),
        "orders": clean_orders(load_bronze("orders")),
        "order_items": clean_order_items(load_bronze("order_items")),
        "order_payments": clean_order_payments(load_bronze("order_payments")),
        "order_reviews": clean_order_reviews(load_bronze("order_reviews")),
        "products": clean_products(load_bronze("products"), translation),
        "category_translation": translation,
    }
    for name, df in silver.items():
        write_delta(df, SILVER_DIR / name, mode="overwrite")
        log.info("silver_%s written: %d rows x %d cols", name, len(df), df.shape[1])
    return silver


def load_silver(table: str) -> pd.DataFrame:
    return read_delta(SILVER_DIR / table)


assert set(SOURCE_FILES) <= {"customers", "sellers", "geolocation", "orders", "order_items",
                             "order_payments", "order_reviews", "products", "category_translation"}
