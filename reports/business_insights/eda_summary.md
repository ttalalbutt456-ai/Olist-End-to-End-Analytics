# EDA summary (computed from Gold)

## Headline KPIs

| kpi | value |
|---|---|
| orders_total | 99,441 |
| orders_revenue | 98,207 |
| gmv_price_brl | 13,494,400.74 |
| freight_brl | 2,241,126.29 |
| gross_revenue_incl_freight_brl | 15,735,527.03 |
| payments_brl | 15,739,137.01 |
| unique_customers | 94,990 |
| active_sellers | 3,053 |
| aov_brl | 160.23 |
| avg_review_score | 4.09 |
| delivered_orders | 96,470 |
| late_rate | 0.07 |
| median_delivery_days | 10.22 |
| mean_delivery_days | 12.56 |
| mean_estimated_days | 23.74 |
| period_start | 2016-09-04 21:15:19 |
| period_end | 2018-10-17 17:30:18 |

## Region view (delivered orders)

| customer_region | orders | late_rate | avg_delivery_days | avg_review | revenue |
|---|---|---|---|---|---|
| North | 1,796 | 0.0857 | 22.5923 | 4.0315 | 409,725.3600 |
| Northeast | 9,044 | 0.1272 | 20.0050 | 3.9703 | 1,872,583.3100 |
| Central-West | 5,624 | 0.0653 | 15.0178 | 4.1285 | 1,013,752.3800 |
| Southeast | 66,193 | 0.0612 | 10.7519 | 4.1795 | 10,159,955.0800 |
| South | 13,813 | 0.0590 | 14.0324 | 4.1913 | 2,279,510.9000 |

## Review score by delay bucket

| delay_bucket | orders | avg_review | negative_share |
|---|---|---|---|
| 8+ days early | 70,929 | 4.3168 | 0.0897 |
| 1-7 days early | 17,234 | 4.2006 | 0.1024 |
| on the day | 1,280 | 4.0336 | 0.1242 |
| 1-3 late | 1,852 | 3.2910 | 0.3213 |
| 4-7 late | 1,748 | 2.1030 | 0.6768 |
| 8-14 late | 1,446 | 1.6708 | 0.8015 |
| 15+ late | 1,335 | 1.7236 | 0.7835 |

## Top categories

| product_category | revenue | items | late_rate | avg_review |
|---|---|---|---|---|
| health_beauty | 1,437,665.780 | 9,634 | 0.075 | 4.229 |
| watches_gifts | 1,298,292.470 | 5,970 | 0.074 | 4.121 |
| bed_bath_table | 1,240,386.130 | 11,097 | 0.074 | 3.999 |
| sports_leisure | 1,147,244.630 | 8,590 | 0.066 | 4.227 |
| computers_accessories | 1,050,941.580 | 7,781 | 0.064 | 4.082 |
| furniture_decor | 899,626.040 | 8,298 | 0.071 | 4.058 |
| housewares | 772,035.140 | 6,915 | 0.054 | 4.193 |
| cool_stuff | 704,086.240 | 3,779 | 0.059 | 4.218 |
| auto | 678,606.640 | 4,204 | 0.073 | 4.145 |
| garden_tools | 579,525.200 | 4,328 | 0.065 | 4.180 |

- Repeat-customer rate: 3.04%
- Sellers generating 80% of revenue: 558 of 3,053
- Jan-Aug revenue growth 2018 vs 2017: 140.4%
- Spearman(seller late rate, seller avg review), sellers with >=30 orders: -0.4728