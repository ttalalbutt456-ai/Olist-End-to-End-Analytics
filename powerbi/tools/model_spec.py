"""Semantic-model specification shared by the TMDL generator (Import/PBIP and Direct Lake/Fabric).

Two profiles are generated from this one spec:
* baseline  - the first working draft of the model (what was measured BEFORE optimisation)
* optimized - the model after VertiPaq Analyzer / Best Practice Analyzer driven changes

Each measure carries a business definition (used for documentation and TMDL descriptions).
"""
from __future__ import annotations

# ------------------------------------------------------------------------- relationships
# (from_table.from_column -> to_table.to_column, active, baseline_cross_filter)
RELATIONSHIPS = [
    ("fact_orders", "customer_key", "dim_customer", "customer_key", True, "single"),
    ("fact_orders", "purchase_date_key", "dim_date", "date_key", True, "single"),
    ("fact_orders", "delivered_date_key", "dim_date", "date_key", False, "single"),
    ("fact_order_items", "customer_key", "dim_customer", "customer_key", True, "single"),
    ("fact_order_items", "seller_key", "dim_seller", "seller_key", True, "both"),     # baseline: bi-directional
    ("fact_order_items", "product_key", "dim_product", "product_key", True, "single"),
    ("fact_order_items", "purchase_date_key", "dim_date", "date_key", True, "single"),
]

# ------------------------------------------------------------------------- column policy
# Columns kept in the OPTIMIZED model (everything else in the Gold table is removed).
OPTIMIZED_KEEP = {
    "dim_date": ["date_key", "date", "year", "quarter_label", "month", "month_name", "month_short", "year_month",
                 "year_month_key", "day_name", "day_of_week"],
    "dim_customer": ["customer_key", "customer_city", "customer_state", "customer_region"],
    "dim_seller": ["seller_key", "seller_id", "seller_city", "seller_state", "seller_region"],
    "dim_product": ["product_key", "product_category", "weight_band"],
    "fact_orders": ["customer_key", "customer_unique_key", "purchase_date_key", "delivered_date_key", "order_status",
                    "payment_value", "payment_type_main", "review_score", "delivery_days",
                    "estimated_delivery_days", "approval_hours", "delay_days", "delivery_bucket", "delivery_bucket_sort",
                    "is_delivered", "is_late", "is_revenue_order", "has_review", "is_negative_review",
                    "dq_date_sequence_issue"],   # order_value, item_count removed after BPA ("Remove unnecessary columns")
    "fact_order_items": ["order_key", "customer_key", "seller_key", "product_key", "purchase_date_key", "price",
                         "freight_value", "item_total", "is_revenue_order", "is_delivered", "is_late", "review_score"],
    "security_user_region": ["user_principal_name", "region"],
}
MONEY_COLUMNS = {"price", "freight_value", "item_total", "payment_value", "items_value", "order_value"}
# Optimized: values rounded to 0.1 day before load (enough precision for averages; far fewer distinct values)
ROUND_1DP = {"delivery_days", "estimated_delivery_days", "approval_hours"}
KEY_COLUMNS = {"dim_date": "date_key", "dim_customer": "customer_key", "dim_seller": "seller_key",
               "dim_product": "product_key"}
SORT_BY = {("dim_date", "month_name"): "month", ("dim_date", "month_short"): "month",
           ("dim_date", "day_name"): "day_of_week", ("fact_orders", "delivery_bucket"): "delivery_bucket_sort",
           ("dim_date", "year_month"): "year_month_key"}   # added after BPA ("Month (as a string) must be sorted")

DISPLAY_NAMES = {  # friendly names for the optimized model (baseline keeps raw snake_case)
}

# ------------------------------------------------------------ descriptions and data categories (optimized model)
# Added after the Tabular Editor 2 Best Practice Analyzer run ("Visible objects with no description",
# "Add data category for columns").  Hidden columns keep no description: report authors never see them.
TABLE_DESCRIPTIONS = {
    "_Measures": "Home table for all DAX measures (no data).",
    "dim_date": "Calendar, one row per day. Role-playing: purchase date (active) and delivery date (inactive).",
    "dim_customer": "Customer (one row per customer_id) with city, state and region; RLS filters this table.",
    "dim_seller": "Seller, one row per seller, with location.",
    "dim_product": "Product, one row per product, with English category and weight band.",
    "fact_orders": "One row per order: status, payment, delivery timing, lateness and the latest review.",
    "fact_order_items": "One row per order line: price, freight, product and seller.",
    "security_user_region": "Maps user principal names to the region they may see (dynamic RLS). Hidden.",
}
COLUMN_DESCRIPTIONS = {
    ("dim_date", "date"): "Calendar date.",
    ("dim_date", "year"): "Calendar year.",
    ("dim_date", "quarter_label"): "Quarter, e.g. Q1.",
    ("dim_date", "month_name"): "Month name (sorted by month number).",
    ("dim_date", "month_short"): "Three-letter month (sorted by month number).",
    ("dim_date", "year_month"): "Year and month, e.g. 2018-03 (sorted by year_month_key).",
    ("dim_date", "day_name"): "Weekday name (sorted Monday to Sunday).",
    ("dim_customer", "customer_city"): "Customer city (standardised: lower case, no accents).",
    ("dim_customer", "customer_state"): "Customer state (two-letter Brazilian UF).",
    ("dim_customer", "customer_region"): "Customer macro-region (IBGE): North, Northeast, Central-West, Southeast, South.",
    ("dim_seller", "seller_id"): "Olist seller identifier (anonymised hash).",
    ("dim_seller", "seller_city"): "Seller city (standardised).",
    ("dim_seller", "seller_state"): "Seller state (two-letter UF).",
    ("dim_seller", "seller_region"): "Seller macro-region.",
    ("dim_product", "product_category"): "Product category in English; 'unknown' when the source has none.",
    ("dim_product", "weight_band"): "Product weight band.",
    ("fact_orders", "order_status"): "Order status from the source (delivered, shipped, canceled, ...).",
    ("fact_orders", "payment_type_main"): "Payment method with the largest share of the order's payment value.",
    ("fact_orders", "delivery_bucket"): "Delivery outcome relative to the promised date: Early 8+ days ... Late 15+ days, Not delivered.",
}
DATA_CATEGORIES = {"customer_city": "City", "seller_city": "City", "customer_state": "StateOrProvince",
                   "seller_state": "StateOrProvince"}
# Optimized model: format strings in the form the BPA formatting rules expect
OPT_FORMATS = {"0.0%": "#,0.0%;-#,0.0%;#,0.0%", "0.00": "#,0.0"}

# Baseline-only calculated columns (denormalising via RELATED - flagged by BPA, removed in optimized)
BASELINE_CALC_COLUMNS = {
    "fact_order_items": [("customer_region_calc", "RELATED(dim_customer[customer_region])", "string"),
                         ("product_category_calc", "RELATED(dim_product[product_category])", "string")],
    "fact_orders": [("late_label_calc", 'IF(fact_orders[is_late], "Late", "On time")', "string")],
}

# ------------------------------------------------------------------------------ measures
# name -> (folder, format, description, optimized_dax, baseline_dax or None (= same))
P = "0.0%"
M = "\\R$ #,0;-\\R$ #,0;\\R$ #,0"
M2 = "\\R$ #,0.00;-\\R$ #,0.00;\\R$ #,0.00"
N = "#,0"
D1 = "#,0.0"
D2 = "0.00"

MEASURES: list[tuple] = [
    # ---------------- Revenue
    ("Total Revenue", "1 Revenue", M,
     "Price + freight of order lines whose order is not canceled/unavailable (BRL).",
     "CALCULATE ( SUM ( fact_order_items[item_total] ), fact_order_items[is_revenue_order] = TRUE () )",
     "SUMX ( FILTER ( fact_order_items, fact_order_items[is_revenue_order] = TRUE () ), fact_order_items[price] + fact_order_items[freight_value] )"),
    ("Product Revenue (GMV)", "1 Revenue", M,
     "Item price only (excludes freight) on revenue orders (BRL).",
     "CALCULATE ( SUM ( fact_order_items[price] ), fact_order_items[is_revenue_order] = TRUE () )",
     "SUMX ( FILTER ( fact_order_items, fact_order_items[is_revenue_order] = TRUE () ), fact_order_items[price] )"),
    ("Freight Revenue", "1 Revenue", M,
     "Freight charged to customers on revenue orders (BRL).",
     "CALCULATE ( SUM ( fact_order_items[freight_value] ), fact_order_items[is_revenue_order] = TRUE () )",
     "SUMX ( FILTER ( fact_order_items, fact_order_items[is_revenue_order] = TRUE () ), fact_order_items[freight_value] )"),
    ("Total Payments", "1 Revenue", M,
     "Sum of customer payments (all methods, incl. installment interest) on revenue orders (BRL).",
     "CALCULATE ( SUM ( fact_orders[payment_value] ), fact_orders[is_revenue_order] = TRUE () )",
     "SUMX ( FILTER ( fact_orders, fact_orders[is_revenue_order] = TRUE () ), fact_orders[payment_value] )"),
    ("Average Order Value", "1 Revenue", M2,
     "Total Revenue / Total Orders.",
     "DIVIDE ( [Total Revenue], [Total Orders] )",
     "[Total Revenue] / [Total Orders]"),
    ("Revenue PY", "1 Revenue", M,
     "Total Revenue for the same period one year earlier.",
     "CALCULATE ( [Total Revenue], SAMEPERIODLASTYEAR ( dim_date[date] ) )",
     "CALCULATE ( [Total Revenue], SAMEPERIODLASTYEAR ( dim_date[date] ), ALL ( dim_date ) )"),
    ("Revenue YoY %", "1 Revenue", P,
     "Sales growth: (Total Revenue - Revenue PY) / Revenue PY. Blank when there is no prior-year revenue.",
     "VAR _cur = [Total Revenue]\nVAR _py = [Revenue PY]\nRETURN IF ( NOT ISBLANK ( _py ), DIVIDE ( _cur - _py, _py ) )",
     "IF ( [Revenue PY] <> 0, ( [Total Revenue] - [Revenue PY] ) / [Revenue PY] )"),
    ("Revenue PM", "1 Revenue", M,
     "Total Revenue in the previous month.",
     "CALCULATE ( [Total Revenue], DATEADD ( dim_date[date], -1, MONTH ) )",
     "CALCULATE ( [Total Revenue], DATEADD ( dim_date[date], -1, MONTH ), ALL ( dim_date ) )"),
    ("Revenue MoM %", "1 Revenue", P,
     "Month-over-month growth of Total Revenue.",
     "VAR _cur = [Total Revenue]\nVAR _pm = [Revenue PM]\nRETURN IF ( NOT ISBLANK ( _pm ), DIVIDE ( _cur - _pm, _pm ) )",
     "IF ( [Revenue PM] <> 0, ( [Total Revenue] - [Revenue PM] ) / [Revenue PM] )"),
    ("Revenue YTD", "1 Revenue", M,
     "Year-to-date Total Revenue.",
     "TOTALYTD ( [Total Revenue], dim_date[date] )",
     "CALCULATE ( [Total Revenue], DATESYTD ( dim_date[date] ), ALL ( dim_date ) )"),
    ("Revenue % of Total", "1 Revenue", P,
     "Share of Total Revenue within the current visual's overall selection.",
     "DIVIDE ( [Total Revenue], CALCULATE ( [Total Revenue], ALLSELECTED () ) )",
     "[Total Revenue] / CALCULATE ( [Total Revenue], ALLSELECTED () )"),
    # ---------------- Orders
    ("Total Orders", "2 Orders", N,
     "Number of orders that are not canceled/unavailable.",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_revenue_order] = TRUE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[is_revenue_order] = TRUE () ) )"),
    ("All Orders", "2 Orders", N,
     "Every order placed, any status.",
     "COUNTROWS ( fact_orders )", None),
    ("Canceled Orders", "2 Orders", N,
     "Orders with status canceled or unavailable.",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_revenue_order] = FALSE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[is_revenue_order] = FALSE () ) )"),
    ("Cancellation Rate", "2 Orders", P,
     "Canceled Orders / All Orders.",
     "DIVIDE ( [Canceled Orders], [All Orders] )", "[Canceled Orders] / [All Orders]"),
    ("Items Sold", "2 Orders", N,
     "Order lines on revenue orders.",
     "CALCULATE ( COUNTROWS ( fact_order_items ), fact_order_items[is_revenue_order] = TRUE () )",
     "COUNTROWS ( FILTER ( fact_order_items, fact_order_items[is_revenue_order] = TRUE () ) )"),
    ("Items per Order", "2 Orders", D2,
     "Items Sold / Total Orders.",
     "DIVIDE ( [Items Sold], [Total Orders] )", "[Items Sold] / [Total Orders]"),
    # ---------------- Customers & sellers
    ("Total Customers", "3 Customers & Sellers", N,
     "Distinct real customers (customer_unique_id) with at least one revenue order.",
     "CALCULATE ( DISTINCTCOUNT ( fact_orders[customer_unique_key] ), fact_orders[is_revenue_order] = TRUE () )",
     "CALCULATE ( DISTINCTCOUNT ( dim_customer[customer_unique_id] ), FILTER ( fact_orders, fact_orders[is_revenue_order] = TRUE () ) )"),
    ("Repeat Customers", "3 Customers & Sellers", N,
     "Customers with more than one revenue order in the selected period.",
     "VAR _c = CALCULATETABLE ( VALUES ( fact_orders[customer_unique_key] ), fact_orders[is_revenue_order] = TRUE () )\n"
     "RETURN COUNTROWS ( FILTER ( _c, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_revenue_order] = TRUE () ) > 1 ) )",
     "COUNTROWS ( FILTER ( VALUES ( dim_customer[customer_unique_id] ), CALCULATE ( COUNTROWS ( FILTER ( fact_orders, fact_orders[is_revenue_order] = TRUE () ) ) ) > 1 ) )"),
    ("Repeat Customer Rate", "3 Customers & Sellers", P,
     "Repeat Customers / Total Customers.",
     "DIVIDE ( [Repeat Customers], [Total Customers] )", "[Repeat Customers] / [Total Customers]"),
    ("Active Sellers", "3 Customers & Sellers", N,
     "Distinct sellers with at least one item on a revenue order.",
     "CALCULATE ( DISTINCTCOUNT ( fact_order_items[seller_key] ), fact_order_items[is_revenue_order] = TRUE () )",
     "CALCULATE ( DISTINCTCOUNT ( fact_order_items[seller_key] ), FILTER ( fact_order_items, fact_order_items[is_revenue_order] = TRUE () ) )"),
    ("Revenue per Seller", "3 Customers & Sellers", M,
     "Total Revenue / Active Sellers.",
     "DIVIDE ( [Total Revenue], [Active Sellers] )", "[Total Revenue] / [Active Sellers]"),
    # ---------------- Delivery
    ("Delivered Orders", "4 Delivery", N,
     "Orders with status delivered and a recorded customer delivery date.",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_delivered] = TRUE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[is_delivered] = TRUE () ) )"),
    ("Late Orders", "4 Delivery", N,
     "Delivered orders that arrived on a calendar day after the estimated (promised) delivery date.",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_late] = TRUE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[is_late] = TRUE () ) )"),
    ("Late Delivery Rate", "4 Delivery", P,
     "Late Orders / Delivered Orders.",
     "DIVIDE ( [Late Orders], [Delivered Orders] )", "[Late Orders] / [Delivered Orders]"),
    ("On-Time Delivery Rate", "4 Delivery", P,
     "Delivered on or before the promised date / Delivered Orders (= 1 - Late Delivery Rate).",
     "DIVIDE ( [Delivered Orders] - [Late Orders], [Delivered Orders] )",
     "1 - [Late Orders] / [Delivered Orders]"),
    ("Avg Delivery Days", "4 Delivery", D1,
     "Average days from purchase to customer delivery (delivered orders).",
     "CALCULATE ( AVERAGE ( fact_orders[delivery_days] ), fact_orders[is_delivered] = TRUE () )",
     "AVERAGEX ( FILTER ( fact_orders, fact_orders[is_delivered] = TRUE () ), fact_orders[delivery_days] )"),
    ("Avg Promised Days", "4 Delivery", D1,
     "Average days from purchase to the estimated delivery date promised to the customer (delivered orders).",
     "CALCULATE ( AVERAGE ( fact_orders[estimated_delivery_days] ), fact_orders[is_delivered] = TRUE () )",
     "AVERAGEX ( FILTER ( fact_orders, fact_orders[is_delivered] = TRUE () ), fact_orders[estimated_delivery_days] )"),
    ("Avg Days Late", "4 Delivery", D1,
     "Average calendar days after the promised date, late orders only.",
     "CALCULATE ( AVERAGE ( fact_orders[delay_days] ), fact_orders[is_late] = TRUE () )",
     "AVERAGEX ( FILTER ( fact_orders, fact_orders[is_late] = TRUE () ), fact_orders[delay_days] )"),
    ("Avg Approval Hours", "4 Delivery", D1,
     "Average hours from purchase to payment approval.",
     "AVERAGE ( fact_orders[approval_hours] )", None),
    # ---------------- Reviews
    ("Average Review Score", "5 Reviews", D2,
     "Mean review score (1-5) of reviewed orders (latest review per order).",
     "AVERAGE ( fact_orders[review_score] )", None),
    ("Reviewed Orders", "5 Reviews", N,
     "Orders with at least one review.",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[has_review] = TRUE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[has_review] = TRUE () ) )"),
    ("Negative Review Rate", "5 Reviews", P,
     "Share of reviewed orders scored 1 or 2.",
     "DIVIDE ( CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_negative_review] = TRUE () ), [Reviewed Orders] )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[is_negative_review] = TRUE () ) ) / [Reviewed Orders]"),
    ("Avg Review - Late", "5 Reviews", D2,
     "Average Review Score of late delivered orders.",
     "CALCULATE ( [Average Review Score], fact_orders[is_late] = TRUE () )",
     "CALCULATE ( [Average Review Score], FILTER ( fact_orders, fact_orders[is_late] = TRUE () ) )"),
    ("Avg Review - On Time", "5 Reviews", D2,
     "Average Review Score of delivered orders that were not late.",
     "CALCULATE ( [Average Review Score], fact_orders[is_delivered] = TRUE (), fact_orders[is_late] = FALSE () )",
     "CALCULATE ( [Average Review Score], FILTER ( fact_orders, fact_orders[is_delivered] = TRUE () && fact_orders[is_late] = FALSE () ) )"),
    ("Review Gap (On Time - Late)", "5 Reviews", D2,
     "How many review points late orders lose versus on-time orders.",
     "[Avg Review - On Time] - [Avg Review - Late]", None),
    ("Negative Review Rate - Late", "5 Reviews", P,
     "Negative Review Rate among late delivered orders.",
     "CALCULATE ( [Negative Review Rate], fact_orders[is_late] = TRUE () )",
     "CALCULATE ( [Negative Review Rate], FILTER ( fact_orders, fact_orders[is_late] = TRUE () ) )"),
    ("Negative Review Rate - On Time", "5 Reviews", P,
     "Negative Review Rate among delivered orders that were not late.",
     "CALCULATE ( [Negative Review Rate], fact_orders[is_delivered] = TRUE (), fact_orders[is_late] = FALSE () )",
     "CALCULATE ( [Negative Review Rate], FILTER ( fact_orders, fact_orders[is_delivered] = TRUE () && fact_orders[is_late] = FALSE () ) )"),
    # ---------------- Seller diagnostics (order-level outcomes seen through the line-grain fact)
    ("Seller Delivered Orders", "6 Seller Diagnostics", N,
     "Distinct delivered orders containing the seller's items.",
     "CALCULATE ( DISTINCTCOUNT ( fact_order_items[order_key] ), fact_order_items[is_delivered] = TRUE () )",
     "CALCULATE ( DISTINCTCOUNT ( fact_order_items[order_key] ), FILTER ( fact_order_items, fact_order_items[is_delivered] = TRUE () ) )"),
    ("Seller Late Rate", "6 Seller Diagnostics", P,
     "Late delivered orders / delivered orders, for orders containing the seller's items.",
     "DIVIDE ( CALCULATE ( DISTINCTCOUNT ( fact_order_items[order_key] ), fact_order_items[is_late] = TRUE () ), [Seller Delivered Orders] )",
     "CALCULATE ( DISTINCTCOUNT ( fact_order_items[order_key] ), FILTER ( fact_order_items, fact_order_items[is_late] = TRUE () ) ) / [Seller Delivered Orders]"),
    ("Seller Avg Review", "6 Seller Diagnostics", D2,
     "Average review score of distinct orders containing the seller's items.",
     "AVERAGEX ( SUMMARIZE ( fact_order_items, fact_order_items[order_key], fact_order_items[review_score] ), fact_order_items[review_score] )",
     None),
    ("Seller Late Rate (30+ orders)", "6 Seller Diagnostics", P,
     "Seller Late Rate shown only for sellers with at least 30 delivered orders (stable estimates).",
     "IF ( [Seller Delivered Orders] >= 30, [Seller Late Rate] )",
     "IF ( [Seller Delivered Orders] >= 30, [Seller Late Rate] )"),
    ("Seller Avg Review (30+ orders)", "6 Seller Diagnostics", D2,
     "Seller Avg Review shown only for sellers with at least 30 delivered orders.",
     "IF ( [Seller Delivered Orders] >= 30, [Seller Avg Review] )", None),
    ("Seller Revenue (30+ orders)", "6 Seller Diagnostics", M,
     "Total Revenue shown only for sellers with at least 30 delivered orders.",
     "IF ( [Seller Delivered Orders] >= 30, [Total Revenue] )", None),
    # ---------------- Data quality
    ("Orders with Date Issues", "7 Data Quality", N,
     "Orders whose lifecycle timestamps are out of sequence (e.g. carrier hand-over before purchase).",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[dq_date_sequence_issue] = TRUE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[dq_date_sequence_issue] = TRUE () ) )"),
    ("Delivered Status Without Date", "7 Data Quality", N,
     "Orders with status delivered but no customer delivery date recorded.",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[order_status] = \"delivered\", fact_orders[is_delivered] = FALSE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[order_status] = \"delivered\" && fact_orders[is_delivered] = FALSE () ) )"),
    ("Orders Without Review", "7 Data Quality", N,
     "Orders that never received a review.",
     "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[has_review] = FALSE () )",
     "COUNTROWS ( FILTER ( fact_orders, fact_orders[has_review] = FALSE () ) )"),
    ("Items Without Category", "7 Data Quality", N,
     "Items sold whose product has no category in the source data.",
     "CALCULATE ( [Items Sold], dim_product[product_category] = \"unknown\" )",
     "CALCULATE ( [Items Sold], FILTER ( dim_product, dim_product[product_category] = \"unknown\" ) )"),
]

# Measures that exist only in the optimized model.  Added after BPA ("Inactive relationships that are never activated"):
# the delivery-date relationship is used through USERELATIONSHIP.
OPTIMIZED_ONLY_MEASURES: list[tuple] = [
    ("Delivered Orders by Delivery Date", "4 Delivery", N,
     "Delivered orders counted on the date they reached the customer (activates the inactive "
     "fact_orders[delivered_date_key] -> dim_date relationship).",
     "CALCULATE ( [Delivered Orders], USERELATIONSHIP ( fact_orders[delivered_date_key], dim_date[date_key] ) )", None),
]

# Measures intentionally left without a format string in the baseline draft (BPA finding)
BASELINE_NO_FORMAT = {"Items per Order", "Revenue per Seller", "Avg Approval Hours", "Cancellation Rate",
                      "Repeat Customer Rate", "Seller Avg Review"}

# ------------------------------------------------------------------------------ RLS
REGIONS = ["North", "Northeast", "Central-West", "Southeast", "South"]
DYNAMIC_ROLE = "Regional Manager (dynamic)"
DYNAMIC_FILTER = (
    "VAR _regions =\n"
    "    CALCULATETABLE (\n"
    "        VALUES ( security_user_region[region] ),\n"
    "        security_user_region[user_principal_name] = USERPRINCIPALNAME ()\n"
    "    )\n"
    "RETURN\n"
    "    \"ALL\" IN _regions || dim_customer[customer_region] IN _regions"
)
