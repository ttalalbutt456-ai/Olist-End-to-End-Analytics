# Great Expectations validation results

Generated: 2026-12-06T20:52:15Z

Total expectations: **97**, passed: **95**, failed: **2**

## Summary by suite

| layer | suite | expectations | passed | failed |
|---|---|---|---|---|
| gold | gold_dim_customer | 5 | 5 | 0 |
| gold | gold_dim_date | 3 | 3 | 0 |
| gold | gold_dim_product | 4 | 4 | 0 |
| gold | gold_dim_seller | 3 | 3 | 0 |
| gold | gold_fact_order_items | 11 | 11 | 0 |
| gold | gold_fact_orders | 11 | 11 | 0 |
| silver | silver_category_translation | 2 | 2 | 0 |
| silver | silver_customers | 8 | 8 | 0 |
| silver | silver_geolocation | 4 | 4 | 0 |
| silver | silver_order_items | 10 | 10 | 0 |
| silver | silver_order_payments | 5 | 5 | 0 |
| silver | silver_order_reviews | 7 | 6 | 1 |
| silver | silver_orders | 12 | 11 | 1 |
| silver | silver_products | 7 | 7 | 0 |
| silver | silver_sellers | 5 | 5 | 0 |

## Detail

| layer | suite | expectation | column | success | element_count | unexpected_count | unexpected_percent |
|---|---|---|---|---|---|---|---|
| silver | silver_customers | expect_table_row_count_to_be_between |  | True |  |  |  |
| silver | silver_customers | expect_column_values_to_not_be_null | customer_id | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_customers | expect_column_values_to_be_unique | customer_id | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_customers | expect_column_values_to_not_be_null | customer_unique_id | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_customers | expect_column_values_to_match_regex | customer_zip_code_prefix | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_customers | expect_column_values_to_be_in_set | customer_state | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_customers | expect_column_values_to_not_be_null | customer_region | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_customers | expect_column_values_to_be_in_set | _zip_geolocated | True | 99441.0000 | 279.0000 | 0.2806 |
| silver | silver_sellers | expect_column_values_to_not_be_null | seller_id | True | 3095.0000 | 0.0000 | 0.0000 |
| silver | silver_sellers | expect_column_values_to_be_unique | seller_id | True | 3095.0000 | 0.0000 | 0.0000 |
| silver | silver_sellers | expect_column_values_to_match_regex | seller_zip_code_prefix | True | 3095.0000 | 0.0000 | 0.0000 |
| silver | silver_sellers | expect_column_values_to_be_in_set | seller_state | True | 3095.0000 | 0.0000 | 0.0000 |
| silver | silver_sellers | expect_column_values_to_be_in_set | _zip_geolocated | True | 3095.0000 | 7.0000 | 0.2262 |
| silver | silver_orders | expect_column_values_to_not_be_null | order_id | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_values_to_be_unique | order_id | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_values_to_not_be_null | customer_id | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_values_to_be_unique | customer_id | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_values_to_be_in_set | order_status | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_values_to_not_be_null | order_purchase_timestamp | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_values_to_not_be_null | order_estimated_delivery_date | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_values_to_be_in_set | _ri_customer_exists | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_pair_values_a_to_be_greater_than_b | order_approved_at >= order_purchase_timestamp | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_pair_values_a_to_be_greater_than_b | order_delivered_customer_date >= order_purchase_timestamp | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_orders | expect_column_pair_values_a_to_be_greater_than_b | order_delivered_carrier_date >= order_purchase_timestamp | False | 99441.0000 | 166.0000 | 0.1700 |
| silver | silver_orders | expect_column_pair_values_a_to_be_greater_than_b | order_estimated_delivery_date >= order_purchase_timestamp | True | 99441.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_compound_columns_to_be_unique | ['order_id', 'order_item_id'] | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_not_be_null | product_id | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_not_be_null | seller_id | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_be_between | order_item_id | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_be_between | price | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_be_between | freight_value | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_not_be_null | shipping_limit_date | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_be_in_set | _ri_order_exists | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_be_in_set | _ri_product_exists | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_items | expect_column_values_to_be_in_set | _ri_seller_exists | True | 112650.0000 | 0.0000 | 0.0000 |
| silver | silver_order_payments | expect_compound_columns_to_be_unique | ['order_id', 'payment_sequential'] | True | 103886.0000 | 0.0000 | 0.0000 |
| silver | silver_order_payments | expect_column_values_to_be_in_set | payment_type | True | 103886.0000 | 0.0000 | 0.0000 |
| silver | silver_order_payments | expect_column_values_to_be_between | payment_value | True | 103886.0000 | 0.0000 | 0.0000 |
| silver | silver_order_payments | expect_column_values_to_be_between | payment_installments | True | 103886.0000 | 2.0000 | 0.0019 |
| silver | silver_order_payments | expect_column_values_to_be_in_set | _ri_order_exists | True | 103886.0000 | 0.0000 | 0.0000 |
| silver | silver_order_reviews | expect_column_values_to_not_be_null | review_id | True | 99224.0000 | 0.0000 | 0.0000 |
| silver | silver_order_reviews | expect_compound_columns_to_be_unique | ['review_id', 'order_id'] | True | 99224.0000 | 0.0000 | 0.0000 |
| silver | silver_order_reviews | expect_column_pair_values_a_to_be_greater_than_b | review_answer_timestamp >= review_creation_date | True | 99224.0000 | 0.0000 | 0.0000 |
| silver | silver_order_reviews | expect_column_values_to_be_in_set | review_score | True | 99224.0000 | 0.0000 | 0.0000 |
| silver | silver_order_reviews | expect_column_values_to_not_be_null | review_creation_date | True | 99224.0000 | 0.0000 | 0.0000 |
| silver | silver_order_reviews | expect_column_values_to_be_in_set | _ri_order_exists | True | 99224.0000 | 0.0000 | 0.0000 |
| silver | silver_order_reviews | expect_column_values_to_be_unique | order_id | False | 99224.0000 | 1098.0000 | 1.1066 |
| silver | silver_products | expect_column_values_to_not_be_null | product_id | True | 32951.0000 | 0.0000 | 0.0000 |
| silver | silver_products | expect_column_values_to_be_unique | product_id | True | 32951.0000 | 0.0000 | 0.0000 |
| silver | silver_products | expect_column_values_to_not_be_null | product_category_name | True | 32951.0000 | 610.0000 | 1.8512 |
| silver | silver_products | expect_column_values_to_be_in_set | _translated_when_categorised | True | 32951.0000 | 0.0000 | 0.0000 |
| silver | silver_products | expect_column_values_to_be_between | product_weight_g | True | 32951.0000 | 0.0000 | 0.0000 |
| silver | silver_products | expect_column_values_to_be_between | product_length_cm | True | 32951.0000 | 0.0000 | 0.0000 |
| silver | silver_products | expect_column_values_to_be_between | product_photos_qty | True | 32951.0000 | 0.0000 | 0.0000 |
| silver | silver_geolocation | expect_column_values_to_match_regex | geolocation_zip_code_prefix | True | 720496.0000 | 0.0000 | 0.0000 |
| silver | silver_geolocation | expect_column_values_to_be_between | geolocation_lat | True | 720496.0000 | 27.0000 | 0.0037 |
| silver | silver_geolocation | expect_column_values_to_be_between | geolocation_lng | True | 720496.0000 | 23.0000 | 0.0032 |
| silver | silver_geolocation | expect_column_values_to_be_in_set | geolocation_state | True | 720496.0000 | 0.0000 | 0.0000 |
| silver | silver_category_translation | expect_column_values_to_be_unique | product_category_name | True | 71.0000 | 0.0000 | 0.0000 |
| silver | silver_category_translation | expect_column_values_to_not_be_null | product_category_name_english | True | 71.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_date | expect_column_values_to_be_unique | date_key | True | 1096.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_date | expect_column_values_to_not_be_null | date_key | True | 1096.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_date | expect_table_row_count_to_equal |  | True |  |  |  |
| gold | gold_dim_customer | expect_column_values_to_be_unique | customer_key | True | 99442.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_customer | expect_column_values_to_be_unique | customer_id | True | 99442.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_customer | expect_column_values_to_not_be_null | customer_region | True | 99442.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_customer | expect_column_values_to_be_in_set | customer_region | True | 99442.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_customer | expect_table_row_count_to_equal |  | True |  |  |  |
| gold | gold_dim_seller | expect_column_values_to_be_unique | seller_key | True | 3096.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_seller | expect_column_values_to_be_unique | seller_id | True | 3096.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_seller | expect_table_row_count_to_equal |  | True |  |  |  |
| gold | gold_dim_product | expect_column_values_to_be_unique | product_key | True | 32952.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_product | expect_column_values_to_be_unique | product_id | True | 32952.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_product | expect_column_values_to_not_be_null | product_category | True | 32952.0000 | 0.0000 | 0.0000 |
| gold | gold_dim_product | expect_table_row_count_to_equal |  | True |  |  |  |
| gold | gold_fact_orders | expect_column_values_to_be_unique | order_key | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_unique | order_id | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_table_row_count_to_equal |  | True |  |  |  |
| gold | gold_fact_orders | expect_column_values_to_be_in_set | _fk_customer_in_dim | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_in_set | _fk_purchase_date_in_dim | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_in_set | _fk_delivered_date_in_dim | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_in_set | _late_implies_delivered | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_between | customer_key | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_between | review_score | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_between | payment_value | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_orders | expect_column_values_to_be_between | delivery_days | True | 99441.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_unique | order_item_key | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_compound_columns_to_be_unique | ['order_id', 'order_item_id'] | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_table_row_count_to_equal |  | True |  |  |  |
| gold | gold_fact_order_items | expect_column_values_to_be_in_set | _fk_customer_in_dim | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_in_set | _fk_seller_in_dim | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_in_set | _fk_product_in_dim | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_in_set | _fk_date_in_dim | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_in_set | _total_equals_price_plus_freight | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_between | seller_key | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_between | product_key | True | 112650.0000 | 0.0000 | 0.0000 |
| gold | gold_fact_order_items | expect_column_values_to_be_between | price | True | 112650.0000 | 0.0000 | 0.0000 |