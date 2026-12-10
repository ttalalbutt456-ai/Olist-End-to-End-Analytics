# Fabric notebook source
# Gold layer (PySpark) - star schema consumed by the Direct Lake semantic model.  Mirrors src/olist/gold.py.
# Grain: fact_order_items = one row per order line; fact_orders = one row per order.

# CELL ********************
from pyspark.sql import Window
from pyspark.sql import functions as F

UNKNOWN = -1

def save(df, name):
    # V-Order is on by default in Fabric; it optimises Parquet layout for Direct Lake / VertiPaq.
    df.write.mode("overwrite").option("overwriteSchema", "true").format("delta").saveAsTable(name)
    print(name, spark.table(name).count())

def dkey(col):
    return F.date_format(col, "yyyyMMdd").cast("int")

def surrogate(df, natural, key):
    return df.withColumn(key, F.row_number().over(Window.orderBy(natural)).cast("int"))

def np_round(c, n):
    """Round like pandas/numpy (rint(x * 10**n) / 10**n, ties to even).  F.round rounds ties up, which changed
    1,533 duration values in fact_orders in the first Fabric run."""
    return F.rint(c * (10 ** n)) / (10 ** n)

def haversine(lat1, lng1, lat2, lng2):
    r = F.lit(6371.0)
    dlat, dlng = F.radians(lat2 - lat1), F.radians(lng2 - lng1)
    a = F.sin(dlat / 2) ** 2 + F.cos(F.radians(lat1)) * F.cos(F.radians(lat2)) * F.sin(dlng / 2) ** 2
    return np_round(r * 2 * F.asin(F.sqrt(a)), 1)

# CELL ********************  dim_date
dates = spark.sql("SELECT explode(sequence(to_date('2016-01-01'), to_date('2018-12-31'), interval 1 day)) AS date")
dim_date = (dates.select(dkey("date").alias("date_key"), F.col("date").cast("timestamp").alias("date"),
                         F.year("date").cast("smallint").alias("year"), F.quarter("date").cast("tinyint").alias("quarter"),
                         F.concat(F.lit("Q"), F.quarter("date")).alias("quarter_label"),
                         F.month("date").cast("tinyint").alias("month"), F.date_format("date", "MMMM").alias("month_name"),
                         F.date_format("date", "MMM").alias("month_short"), F.date_format("date", "yyyy-MM").alias("year_month"),
                         (F.year("date") * 100 + F.month("date")).cast("int").alias("year_month_key"),
                         F.dayofmonth("date").cast("tinyint").alias("day_of_month"),
                         (((F.dayofweek("date") + 5) % 7) + 1).cast("tinyint").alias("day_of_week"),
                         F.date_format("date", "EEEE").alias("day_name"),
                         (((F.dayofweek("date") + 5) % 7) + 1 >= 6).alias("is_weekend"),
                         F.weekofyear("date").cast("tinyint").alias("week_of_year")))
save(dim_date, "dim_date")

# CELL ********************  dimensions
zips = spark.table("silver_zip_centroids").select("zip_code_prefix", "zip_lat", "zip_lng")
c = surrogate(spark.table("silver_customers"), "customer_id", "customer_key")
uk = (spark.table("silver_customers").select("customer_unique_id").distinct()
      .withColumn("customer_unique_key", F.row_number().over(Window.orderBy("customer_unique_id")).cast("int")))
c = c.join(uk, "customer_unique_id", "left")
c = (c.join(zips, c.customer_zip_code_prefix == zips.zip_code_prefix, "left")
      .select("customer_key", "customer_id", "customer_unique_id", "customer_unique_key", "customer_zip_code_prefix", "customer_city",
              "customer_state", "customer_region", F.col("zip_lat").alias("customer_lat"), F.col("zip_lng").alias("customer_lng")))
unknown_c = spark.createDataFrame([(UNKNOWN, "UNKNOWN", "UNKNOWN", UNKNOWN, "00000", "unknown", "NA", "Unknown", None, None)], c.schema)
dim_customer = unknown_c.unionByName(c)
save(dim_customer, "dim_customer")

s = surrogate(spark.table("silver_sellers"), "seller_id", "seller_key")
s = (s.join(zips, s.seller_zip_code_prefix == zips.zip_code_prefix, "left")
      .select("seller_key", "seller_id", "seller_zip_code_prefix", "seller_city", "seller_state", "seller_region",
              F.col("zip_lat").alias("seller_lat"), F.col("zip_lng").alias("seller_lng")))
dim_seller = spark.createDataFrame([(UNKNOWN, "UNKNOWN", "00000", "unknown", "NA", "Unknown", None, None)], s.schema).unionByName(s)
save(dim_seller, "dim_seller")

p = surrogate(spark.table("silver_products"), "product_id", "product_key")
p = p.select("product_key", "product_id",
             F.coalesce("product_category_name_english", F.lit("unknown")).alias("product_category"),
             F.coalesce("product_category_name", F.lit("desconhecido")).alias("product_category_pt"),
             "product_name_length", "product_description_length", "product_photos_qty", "product_weight_g",
             "product_length_cm", "product_height_cm", "product_width_cm", "product_volume_cm3",
             F.when(F.col("product_weight_g").isNull(), "unknown").when(F.col("product_weight_g") <= 500, "<=0.5kg")
              .when(F.col("product_weight_g") <= 2000, "0.5-2kg").when(F.col("product_weight_g") <= 10000, "2-10kg")
              .otherwise(">10kg").alias("weight_band"))
unknown_p = spark.createDataFrame([(UNKNOWN, "UNKNOWN", "unknown", "desconhecido") + (None,) * 8 + ("unknown",)], p.schema)
dim_product = unknown_p.unionByName(p)
save(dim_product, "dim_product")

# CELL ********************  fact_orders (order grain)
o = spark.table("silver_orders")
items = spark.table("silver_order_items")
pays = spark.table("silver_order_payments")
rev = spark.table("silver_order_reviews").where("is_latest_review_for_order").select("order_id", "review_score", "has_comment")
it_agg = items.groupBy("order_id").agg(F.count("*").cast("smallint").alias("item_count"),
                                       F.countDistinct("seller_id").cast("smallint").alias("seller_count"),
                                       F.countDistinct("product_id").cast("smallint").alias("product_count"),
                                       np_round(F.sum("price"), 2).alias("items_value"),
                                       np_round(F.sum("freight_value"), 2).alias("freight_value"))
pay_agg = pays.groupBy("order_id").agg(np_round(F.sum("payment_value"), 2).alias("payment_value"),
                                       F.max("payment_installments").alias("payment_installments_max"),
                                       F.countDistinct("payment_type").alias("payment_methods"))
w = Window.partitionBy("order_id").orderBy(F.col("payment_value").desc())
main_type = pays.withColumn("rn", F.row_number().over(w)).where("rn = 1").select("order_id", F.col("payment_type").alias("payment_type_main"))
ck = spark.table("dim_customer").select("customer_id", "customer_key", "customer_unique_key")
delay = F.datediff(F.to_date("order_delivered_customer_date"), F.to_date("order_estimated_delivery_date"))
is_delivered = (F.col("order_status") == "delivered") & F.col("order_delivered_customer_date").isNotNull()
fo = (o.join(ck, "customer_id", "left").join(it_agg, "order_id", "left").join(pay_agg, "order_id", "left")
       .join(main_type, "order_id", "left").join(rev, "order_id", "left")
       .select("order_id", F.coalesce("customer_key", F.lit(UNKNOWN)).alias("customer_key"),
               F.coalesce("customer_unique_key", F.lit(UNKNOWN)).alias("customer_unique_key"), "order_status",
               F.col("order_purchase_timestamp").alias("purchase_timestamp"),
               dkey("order_purchase_timestamp").alias("purchase_date_key"), dkey("order_approved_at").alias("approved_date_key"),
               dkey("order_delivered_customer_date").alias("delivered_date_key"),
               dkey("order_estimated_delivery_date").alias("estimated_delivery_date_key"),
               F.coalesce("item_count", F.lit(0)).alias("item_count"), F.coalesce("seller_count", F.lit(0)).alias("seller_count"),
               F.coalesce("product_count", F.lit(0)).alias("product_count"), "items_value", "freight_value", "payment_value",
               "payment_installments_max", "payment_methods", "payment_type_main", "review_score", "has_comment",
               np_round(F.coalesce("items_value", F.lit(0)) + F.coalesce("freight_value", F.lit(0)), 2).alias("order_value"),
               is_delivered.alias("is_delivered"),
               np_round((F.unix_timestamp("order_delivered_customer_date") - F.unix_timestamp("order_purchase_timestamp")) / 86400, 2).alias("delivery_days"),
               np_round((F.unix_timestamp("order_estimated_delivery_date") - F.unix_timestamp("order_purchase_timestamp")) / 86400, 2).alias("estimated_delivery_days"),
               np_round((F.unix_timestamp("order_approved_at") - F.unix_timestamp("order_purchase_timestamp")) / 3600, 2).alias("approval_hours"),
               np_round((F.unix_timestamp("order_delivered_carrier_date") - F.unix_timestamp("order_purchase_timestamp")) / 86400, 2).alias("carrier_handover_days"),
               F.when(is_delivered, delay).cast("smallint").alias("delay_days"),
               (is_delivered & (delay > 0)).alias("is_late"),
               (~F.col("order_status").isin("canceled", "unavailable")).alias("is_revenue_order"),
               F.col("review_score").isNotNull().alias("has_review"),
               F.coalesce(F.col("review_score") <= 2, F.lit(False)).alias("is_negative_review"),
               "dq_date_sequence_issue")
       .withColumn("has_comment", F.coalesce("has_comment", F.lit(False)))
       .withColumn("is_late", F.coalesce("is_late", F.lit(False))))
dd = F.col("delay_days")
bucket = (F.when(~F.col("is_delivered"), "Not delivered").when(dd <= -8, "Early 8+ days").when(dd <= -1, "Early 1-7 days")
           .when(dd == 0, "On promised day").when(dd <= 3, "Late 1-3 days").when(dd <= 7, "Late 4-7 days")
           .when(dd <= 14, "Late 8-14 days").otherwise("Late 15+ days"))
bucket_sort = (F.when(~F.col("is_delivered"), 8).when(dd <= -8, 1).when(dd <= -1, 2).when(dd == 0, 3).when(dd <= 3, 4)
                .when(dd <= 7, 5).when(dd <= 14, 6).otherwise(7)).cast("tinyint")
fo = fo.withColumn("delivery_bucket", bucket).withColumn("delivery_bucket_sort", bucket_sort)
fo = fo.withColumn("order_key", F.row_number().over(Window.orderBy("purchase_timestamp", "order_id")).cast("int"))
save(fo, "fact_orders")

# CELL ********************  fact_order_items (line grain)
fo_t = spark.table("fact_orders").select("order_id", "order_key", "customer_key", "purchase_date_key", "order_status",
                                         "is_revenue_order", "is_delivered", "is_late", "review_score")
sk = spark.table("dim_seller").select("seller_id", "seller_key", "seller_lat", "seller_lng")
pk = spark.table("dim_product").select("product_id", "product_key")
cg = spark.table("dim_customer").select("customer_key", "customer_lat", "customer_lng")
fi = (items.join(fo_t, "order_id", "left").join(sk, "seller_id", "left").join(pk, "product_id", "left").join(cg, "customer_key", "left")
      .select("order_id", F.col("order_item_id").cast("smallint").alias("order_item_id"), "order_key", "customer_key",
              F.coalesce("seller_key", F.lit(UNKNOWN)).alias("seller_key"), F.coalesce("product_key", F.lit(UNKNOWN)).alias("product_key"),
              "purchase_date_key", dkey("shipping_limit_date").alias("shipping_limit_date_key"), "price", "freight_value",
              np_round(F.col("price") + F.col("freight_value"), 2).alias("item_total"), "order_status", "is_revenue_order",
              "is_delivered", "is_late", "review_score",
              haversine(F.col("seller_lat"), F.col("seller_lng"), F.col("customer_lat"), F.col("customer_lng")).alias("seller_customer_distance_km")))
fi = fi.withColumn("order_item_key", F.row_number().over(Window.orderBy("order_key", "order_item_id")).cast("int"))
save(fi, "fact_order_items")

# CELL ********************  security mapping for dynamic RLS (demo identities only)
sec = spark.createDataFrame([(f"manager.{r.lower().replace('-', '')}@olist-demo.example", r)
                             for r in ["North", "Northeast", "Central-West", "Southeast", "South"]]
                            + [("director.national@olist-demo.example", "ALL")], "user_principal_name string, region string")
save(sec, "security_user_region")

# CELL ********************  reconciliation evidence
display(spark.sql("""
SELECT (SELECT COUNT(*) FROM fact_order_items) AS fact_items_rows, (SELECT COUNT(*) FROM silver_order_items) AS silver_items_rows,
       (SELECT COUNT(*) FROM fact_orders) AS fact_orders_rows, (SELECT COUNT(*) FROM silver_orders) AS silver_orders_rows,
       (SELECT ROUND(SUM(price),2) FROM fact_order_items) AS fact_price_sum, (SELECT ROUND(SUM(price),2) FROM silver_order_items) AS silver_price_sum,
       (SELECT COUNT(*) FROM fact_order_items WHERE seller_key = -1 OR product_key = -1 OR customer_key = -1) AS unknown_member_rows
"""))
