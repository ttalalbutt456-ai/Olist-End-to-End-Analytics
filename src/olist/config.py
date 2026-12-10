"""Central configuration: paths, source contracts and business constants.

Every pipeline stage imports from here so that paths and rules are defined once.
"""
from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw" / "csv"
INCOMING_DIR = DATA_DIR / "incoming"          # late data drops land here (one sub-folder per batch)
BRONZE_DIR = DATA_DIR / "bronze"
SILVER_DIR = DATA_DIR / "silver"
GOLD_DIR = DATA_DIR / "gold"
GOLD_PBI_DIR = GOLD_DIR / "powerbi"           # single-file parquet snapshots for Power BI Desktop import
ML_DIR = DATA_DIR / "ml"

REPORTS_DIR = PROJECT_ROOT / "reports"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
EVIDENCE_DIR = PROJECT_ROOT / "evidence"
DOCS_DIR = PROJECT_ROOT / "documentation"
MLRUNS_DIR = ARTIFACTS_DIR / "experiment_tracking"

# --------------------------------------------------------------------------------------
# Source contract: the nine Olist CSV files, their logical table names and the exact
# column list we expect.  Ingestion validates every file against this contract
# (schema-drift detection) before writing to Bronze.
# --------------------------------------------------------------------------------------
SOURCE_FILES: dict[str, dict] = {
    "customers": {
        "file": "olist_customers_dataset.csv",
        "columns": ["customer_id", "customer_unique_id", "customer_zip_code_prefix",
                    "customer_city", "customer_state"],
        "key": ["customer_id"],
    },
    "geolocation": {
        "file": "olist_geolocation_dataset.csv",
        "columns": ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng",
                    "geolocation_city", "geolocation_state"],
        "key": None,  # no natural key in the source (many points per zip prefix)
    },
    "order_items": {
        "file": "olist_order_items_dataset.csv",
        "columns": ["order_id", "order_item_id", "product_id", "seller_id",
                    "shipping_limit_date", "price", "freight_value"],
        "key": ["order_id", "order_item_id"],
    },
    "order_payments": {
        "file": "olist_order_payments_dataset.csv",
        "columns": ["order_id", "payment_sequential", "payment_type",
                    "payment_installments", "payment_value"],
        "key": ["order_id", "payment_sequential"],
    },
    "order_reviews": {
        "file": "olist_order_reviews_dataset.csv",
        "columns": ["review_id", "order_id", "review_score", "review_comment_title",
                    "review_comment_message", "review_creation_date", "review_answer_timestamp"],
        "key": ["review_id", "order_id"],
    },
    "orders": {
        "file": "olist_orders_dataset.csv",
        "columns": ["order_id", "customer_id", "order_status", "order_purchase_timestamp",
                    "order_approved_at", "order_delivered_carrier_date",
                    "order_delivered_customer_date", "order_estimated_delivery_date"],
        "key": ["order_id"],
    },
    "products": {
        "file": "olist_products_dataset.csv",
        "columns": ["product_id", "product_category_name", "product_name_lenght",
                    "product_description_lenght", "product_photos_qty", "product_weight_g",
                    "product_length_cm", "product_height_cm", "product_width_cm"],
        "key": ["product_id"],
    },
    "sellers": {
        "file": "olist_sellers_dataset.csv",
        "columns": ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
        "key": ["seller_id"],
    },
    "category_translation": {
        "file": "product_category_name_translation.csv",
        "columns": ["product_category_name", "product_category_name_english"],
        "key": ["product_category_name"],
    },
}

# --------------------------------------------------------------------------------------
# Business constants
# --------------------------------------------------------------------------------------
# Brazil's five official macro-regions (IBGE).  Used for regional RLS and analysis.
STATE_TO_REGION: dict[str, str] = {
    **{s: "North" for s in ["AC", "AP", "AM", "PA", "RO", "RR", "TO"]},
    **{s: "Northeast" for s in ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"]},
    **{s: "Central-West" for s in ["DF", "GO", "MT", "MS"]},
    **{s: "Southeast" for s in ["ES", "MG", "RJ", "SP"]},
    **{s: "South" for s in ["PR", "RS", "SC"]},
}
REGIONS = ["North", "Northeast", "Central-West", "Southeast", "South"]

ORDER_STATUSES = ["created", "approved", "invoiced", "processing", "shipped",
                  "delivered", "canceled", "unavailable"]
# Orders that never generate revenue
NON_REVENUE_STATUSES = {"canceled", "unavailable"}
PAYMENT_TYPES = ["credit_card", "boleto", "voucher", "debit_card", "not_defined"]

# Brazil bounding box (generous) used to flag impossible geolocation points
BRAZIL_LAT = (-34.0, 5.5)
BRAZIL_LNG = (-74.5, -28.5)

RANDOM_SEED = 42
