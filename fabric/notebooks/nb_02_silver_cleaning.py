# Fabric notebook source
# Silver layer (PySpark).  Mirrors src/olist/cleaning.py rule-for-rule so local and Fabric outputs reconcile.
# Default lakehouse: lh_olist.  Reads bronze_* tables, writes silver_* Delta tables (overwrite = idempotent rebuild).

# CELL ********************
from pyspark.sql import Window
from pyspark.sql import functions as F

STATE_TO_REGION = {**{s: "North" for s in ["AC", "AP", "AM", "PA", "RO", "RR", "TO"]},
                   **{s: "Northeast" for s in ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"]},
                   **{s: "Central-West" for s in ["DF", "GO", "MT", "MS"]},
                   **{s: "Southeast" for s in ["ES", "MG", "RJ", "SP"]},
                   **{s: "South" for s in ["PR", "RS", "SC"]}}
region_map = F.create_map(*[F.lit(x) for kv in STATE_TO_REGION.items() for x in kv])
MANUAL_CAT = {"pc_gamer": "pc_gamer", "portateis_cozinha_e_preparadores_de_alimentos": "portable_kitchen_food_preparers"}
TS = "yyyy-MM-dd HH:mm:ss"

def latest_batch_dedup(df, keys):
    """Latest batch wins per business key (late data drops overwrite earlier versions)."""
    w = Window.partitionBy(*keys).orderBy(F.col("_ingested_at").desc())
    return df.withColumn("_rn", F.row_number().over(w)).where("_rn = 1").drop("_rn")

def np_round(c, n):
    """Round like pandas/numpy (rint(x * 10**n) / 10**n, ties to even).  F.round rounds ties up, which changed
    1,533 duration values in fact_orders in the first Fabric run."""
    return F.rint(c * (10 ** n)) / (10 ** n)

def pad_zip(c):
    return F.lpad(F.trim(F.col(c)), 5, "0")

import unicodedata

@F.udf("string")
def strip_accents(x):
    """Same rule as cleaning.strip_accents: Unicode NFKD, then drop combining marks.  A character list for
    F.translate missed decomposed accents ('a' + U+0303) and the spacing accent in "d´oeste", which NFKD turns
    into a space (3 seller cities differed in the first Fabric run)."""
    if x is None:
        return None
    return "".join(ch for ch in unicodedata.normalize("NFKD", x) if not unicodedata.combining(ch))

def norm_city(c):
    # trim, lower-case, strip accents, collapse spaces - the order used by cleaning.norm_city
    return F.regexp_replace(strip_accents(F.lower(F.trim(F.col(c)))), r"\s+", " ")

def ts(c):
    return F.to_timestamp(F.col(c), TS)

def finish(df):
    return df.drop("_source_file").withColumn("_silver_loaded_at", F.current_timestamp())

def bronze(name):
    """Read a Bronze table; strip a UTF-8 byte-order mark from column names (product_category_name_translation.csv has one)."""
    df = spark.table(f"bronze_{name}")
    return df.toDF(*[c.replace(chr(0xFEFF), "") for c in df.columns])

def save(df, name):
    df.write.mode("overwrite").option("overwriteSchema", "true").format("delta").saveAsTable(f"silver_{name}")
    print(name, spark.table(f"silver_{name}").count())

# CELL ********************
cust = latest_batch_dedup(bronze("customers"), ["customer_id"])
cust = (cust.withColumn("customer_zip_code_prefix", pad_zip("customer_zip_code_prefix"))
            .withColumn("customer_city", norm_city("customer_city"))
            .withColumn("customer_state", F.upper(F.trim("customer_state")))
            .withColumn("customer_region", region_map[F.col("customer_state")])
            .withColumn("dq_invalid_state", F.col("customer_region").isNull()))
save(finish(cust), "customers")

sell = latest_batch_dedup(bronze("sellers"), ["seller_id"])
sell = (sell.withColumn("seller_zip_code_prefix", pad_zip("seller_zip_code_prefix"))
            .withColumn("seller_city", norm_city("seller_city"))
            .withColumn("seller_state", F.upper(F.trim("seller_state")))
            .withColumn("seller_region", region_map[F.col("seller_state")])
            .withColumn("dq_invalid_state", F.col("seller_region").isNull()))
save(finish(sell), "sellers")

# CELL ********************
geo = bronze("geolocation")
geo = (geo.withColumn("geolocation_zip_code_prefix", pad_zip("geolocation_zip_code_prefix"))
          .withColumn("geolocation_lat", F.col("geolocation_lat").cast("double"))
          .withColumn("geolocation_lng", F.col("geolocation_lng").cast("double"))
          .withColumn("geolocation_city", norm_city("geolocation_city"))
          .withColumn("geolocation_state", F.upper(F.trim("geolocation_state"))))
biz = ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"]
geo = geo.dropDuplicates(biz).select(*biz)
geo = geo.withColumn("dq_outside_brazil", ~(F.col("geolocation_lat").between(-34.0, 5.5) &
                                             F.col("geolocation_lng").between(-74.5, -28.5)))
save(geo.withColumn("_silver_loaded_at", F.current_timestamp()), "geolocation")

# Exact median (pandas .median(): the mean of the two middle values) - percentile_approx returned a stored value
# and moved about 9,000 centroids in the first Fabric run.  Most frequent state, ties -> alphabetically first,
# as pandas .mode().iat[0].
valid = (spark.table("silver_geolocation").where(~F.col("dq_outside_brazil"))
         .withColumnRenamed("geolocation_zip_code_prefix", "zip_code_prefix"))
zip_state = (valid.where(F.col("geolocation_state").isNotNull()).groupBy("zip_code_prefix", "geolocation_state").count()
             .withColumn("_rn", F.row_number().over(Window.partitionBy("zip_code_prefix")
                                                    .orderBy(F.col("count").desc(), F.col("geolocation_state"))))
             .where("_rn = 1").select("zip_code_prefix", F.col("geolocation_state").alias("zip_state")))
zips = (valid.groupBy("zip_code_prefix")
        .agg(F.expr("percentile(geolocation_lat, 0.5)").alias("zip_lat"),
             F.expr("percentile(geolocation_lng, 0.5)").alias("zip_lng"),
             F.count("*").alias("zip_points"))
        .join(zip_state, "zip_code_prefix", "left"))
save(zips.withColumn("_silver_loaded_at", F.current_timestamp()), "zip_centroids")

# CELL ********************
o = latest_batch_dedup(bronze("orders"), ["order_id"])
for c in ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
          "order_delivered_customer_date", "order_estimated_delivery_date"]:
    o = o.withColumn(c, ts(c))
p, a, c_, d = (F.col("order_purchase_timestamp"), F.col("order_approved_at"),
               F.col("order_delivered_carrier_date"), F.col("order_delivered_customer_date"))
o = (o.withColumn("order_status", F.lower(F.trim("order_status")))
      .withColumn("dq_delivered_without_date", (F.col("order_status") == "delivered") & d.isNull())
      .withColumn("dq_carrier_before_purchase", F.coalesce(c_ < p, F.lit(False)))
      .withColumn("dq_carrier_before_approval", F.coalesce(c_ < a, F.lit(False)))
      .withColumn("dq_delivered_before_carrier", F.coalesce(d < c_, F.lit(False)))
      .withColumn("dq_date_sequence_issue", F.col("dq_carrier_before_purchase") | F.col("dq_delivered_before_carrier")
                  | F.coalesce(d < p, F.lit(False)) | F.coalesce(a < p, F.lit(False))))
save(finish(o), "orders")

it = latest_batch_dedup(bronze("order_items"), ["order_id", "order_item_id"])
it = (it.withColumn("order_item_id", F.col("order_item_id").cast("int"))
        .withColumn("price", np_round(F.col("price").cast("double"), 2))
        .withColumn("freight_value", np_round(F.col("freight_value").cast("double"), 2))
        .withColumn("shipping_limit_date", ts("shipping_limit_date"))
        .withColumn("dq_zero_freight", F.col("freight_value") == 0))
save(finish(it), "order_items")

pay = latest_batch_dedup(bronze("order_payments"), ["order_id", "payment_sequential"])
pay = (pay.withColumn("payment_sequential", F.col("payment_sequential").cast("int"))
          .withColumn("payment_installments", F.col("payment_installments").cast("int"))
          .withColumn("payment_value", np_round(F.col("payment_value").cast("double"), 2))
          .withColumn("payment_type", F.lower(F.trim("payment_type")))
          .withColumn("dq_zero_installments", F.col("payment_installments") == 0)
          .withColumn("dq_undefined_type", F.col("payment_type") == "not_defined"))
save(finish(pay), "order_payments")

# CELL ********************
rv = latest_batch_dedup(bronze("order_reviews"), ["review_id", "order_id"])
rv = (rv.withColumn("review_score", F.col("review_score").cast("tinyint"))
        .withColumn("review_creation_date", ts("review_creation_date"))
        .withColumn("review_answer_timestamp", ts("review_answer_timestamp"))
        .withColumn("review_comment_title", F.nullif(F.trim(F.regexp_replace("review_comment_title", r"\s+", " ")), F.lit("")))
        .withColumn("review_comment_message", F.nullif(F.trim(F.regexp_replace("review_comment_message", r"\s+", " ")), F.lit("")))
        .withColumn("has_comment", F.col("review_comment_message").isNotNull()))
w = Window.partitionBy("order_id").orderBy(F.col("review_answer_timestamp").desc(), F.col("review_creation_date").desc())
rv = rv.withColumn("review_rank_desc", F.row_number().over(w)).withColumn("is_latest_review_for_order", F.col("review_rank_desc") == 1)
save(finish(rv), "order_reviews")

tr = latest_batch_dedup(bronze("category_translation"), ["product_category_name"])
tr = (tr.withColumn("product_category_name", F.lower(F.trim("product_category_name")))
        .withColumn("product_category_name_english", F.lower(F.trim("product_category_name_english"))))
save(finish(tr), "category_translation")

pr = latest_batch_dedup(bronze("products"), ["product_id"])
pr = (pr.withColumnRenamed("product_name_lenght", "product_name_length")
        .withColumnRenamed("product_description_lenght", "product_description_length"))
for c in ["product_name_length", "product_description_length", "product_photos_qty", "product_weight_g",
          "product_length_cm", "product_height_cm", "product_width_cm"]:
    pr = pr.withColumn(c, F.col(c).cast("double"))
manual = F.create_map(*[F.lit(x) for kv in MANUAL_CAT.items() for x in kv])
pr = (pr.withColumn("product_category_name", F.lower(F.trim("product_category_name")))
        .join(spark.table("silver_category_translation").select("product_category_name", "product_category_name_english"),
              "product_category_name", "left")
        .withColumn("product_category_name_english", F.coalesce("product_category_name_english", manual[F.col("product_category_name")]))
        .withColumn("dq_missing_category", F.col("product_category_name").isNull())
        .withColumn("dq_missing_dimensions", F.col("product_weight_g").isNull() | F.col("product_length_cm").isNull()
                    | F.col("product_height_cm").isNull() | F.col("product_width_cm").isNull())
        .withColumn("dq_zero_weight", F.coalesce(F.col("product_weight_g") == 0, F.lit(False)))  # missing weight -> False, as pandas
        .withColumn("product_volume_cm3", F.col("product_length_cm") * F.col("product_height_cm") * F.col("product_width_cm")))
save(finish(pr), "products")
