# data/

Nothing in this folder is committed to Git (see `.gitignore`): the raw files are licensed by Olist on Kaggle
(CC BY-NC-SA 4.0) and every other layer is re-created from them.

| Folder | Created by | Format | Content |
|---|---|---|---|
| `raw/` | `download_data.py` | zip + 9 CSV | Kaggle `olistbr/brazilian-ecommerce`, checksums verified |
| `incoming/<drop_id>/` | you (late data drop) | CSV | Additional/updated files, same names as the originals |
| `bronze/<table>` | `run_pipeline.py` (ingestion) | Delta | Raw text + `_batch_id`, `_source_file`, `_source_row`, `_ingested_at`; `_ingestion_log` |
| `silver/<table>` | `run_pipeline.py` (cleaning) | Delta | Typed, cleaned, de-duplicated tables with `dq_*` flags; `zip_centroids` |
| `gold/<table>` | `run_pipeline.py` (gold) | Delta | Star schema: `fact_orders`, `fact_order_items`, `dim_*`, `security_user_region` |
| `gold/powerbi/` | `run_pipeline.py` (gold) | Parquet | Single-file snapshots read by the local Power BI model (Import mode) |
| `ml/` | `features.build_ml_dataset()` | Parquet | Late-delivery modelling table (one row per delivered order) |

In Microsoft Fabric the same tables live in the lakehouse `lh_olist` (`Files/landing/olist/<batch>/` for the CSVs,
`Tables/` for the Delta tables).  Column definitions: `documentation/data_dictionary.md`.
