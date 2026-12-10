# Fabric notebook source
# Attach default lakehouse: lh_olist.  Runs after the Copy activities of pl_ingest_olist_bronze.

# PARAMETERS CELL ********************
batch_id = "initial_load"
batch_folder = "landing/olist/initial_load"
pipeline_run_id = "manual"

# CELL ********************
from datetime import datetime, timezone

from pyspark.sql import functions as F

SOURCES = {
    "customers": "olist_customers_dataset.csv", "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv", "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv", "orders": "olist_orders_dataset.csv",
    "products": "olist_products_dataset.csv", "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}
CONTRACT = {
    "customers": ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"],
    "geolocation": ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"],
    "order_items": ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"],
    "order_payments": ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"],
    "order_reviews": ["review_id", "order_id", "review_score", "review_comment_title", "review_comment_message",
                      "review_creation_date", "review_answer_timestamp"],
    "orders": ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
               "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"],
    "products": ["product_id", "product_category_name", "product_name_lenght", "product_description_lenght",
                 "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"],
    "sellers": ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
    "category_translation": ["product_category_name", "product_category_name_english"],
}

# CELL ********************
# Reconcile every Bronze table against an independent count of its landing CSV (multiLine for reviews).
rows = []
now = datetime.now(timezone.utc).isoformat()
for table, file in SOURCES.items():
    path = f"Files/{batch_folder}/{file}"
    src = (spark.read.option("header", True).option("multiLine", True).option("escape", '"').csv(path))
    src_count = src.count()
    bronze = spark.table(f"bronze_{table}").where(F.col("_batch_id") == batch_id)
    bronze_count = bronze.count()
    cols = [c.replace(chr(0xFEFF), "") for c in bronze.columns]   # a BOM in the CSV header must not fail the contract
    missing = [c for c in CONTRACT[table] if c not in cols]
    extra = [c for c in cols if c not in CONTRACT[table] and not c.startswith("_")]
    status = "SUCCEEDED" if (src_count == bronze_count and not missing) else "FAILED"
    if status == "SUCCEEDED" and extra:
        status = "SUCCEEDED_WITH_WARNINGS"
    size = [f.size for f in mssparkutils.fs.ls(f"Files/{batch_folder}") if f.name == file]
    rows.append((batch_id, pipeline_run_id, table, file, int(size[0]) if size else None, src_count, bronze_count,
                 len(cols), ",".join(missing), ",".join(extra), status, now))

log_df = spark.createDataFrame(rows, "batch_id string, pipeline_run_id string, table string, source_file string, "
                                     "file_size_bytes long, source_rows long, bronze_rows long, column_count int, "
                                     "missing_columns string, extra_columns string, status string, audited_at string")
log_df.write.mode("append").option("mergeSchema", "true").saveAsTable("bronze_ingestion_log")
display(log_df)

# CELL ********************
failed = [r for r in rows if r[10] == "FAILED"]
if failed:
    raise Exception(f"Bronze audit failed for: {[r[2] for r in failed]}")
