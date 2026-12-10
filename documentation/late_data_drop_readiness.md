# Late data drop (weeks 6-7) - readiness and runbook

**Status: mechanism implemented and tested on synthetic batches; the instructor's actual drop has not been received,
so validation against the real drop is PENDING.**  Nothing in this repository simulates or stands in for the real drop.

## What the pipeline does with a new batch

| Step | Local (`run_pipeline.py --batch data/incoming/<drop_id>`) | Fabric (`pl_ingest_olist_bronze`, `loadMode=Append`) |
|---|---|---|
| 1. Land | Copy the drop's CSVs (original file names, any subset of the 9) into `data/incoming/<drop_id>/` | Upload to `Files/landing/olist/<drop_id>/` |
| 2. Contract check (schema validation) | Header compared with the contract in `config.SOURCE_FILES`; a **missing** column fails that file (nothing written); **extra** columns are accepted (schema evolution) and reported as `SUCCEEDED_WITH_WARNINGS`; a UTF-8 BOM is detected and stripped | `nb_01_bronze_audit` checks the same contract after the Copy activity and fails the run on a mismatch |
| 3. Incremental Bronze load | Rows **appended** with their own `_batch_id`; Delta `schema_mode="merge"` adds new columns; earlier batches are untouched | Copy activity in Append mode + `_batch_id`, `_source_file`, `_ingested_at` |
| 4. Reconciliation | Bronze rows for the batch = independent CSV record count; written to `bronze/_ingestion_log` | `bronze_ingestion_log` table |
| 5. Silver rebuild | Rebuilt from all Bronze batches; per business key the **latest batch wins** (corrections replace old values, new keys are added) | `nb_02_silver_cleaning` (same rule with a window function) |
| 6. Gold rebuild | Star schema rebuilt; surrogate keys re-assigned deterministically | `nb_03_gold_star_schema` |
| 7. Re-validation | All GX suites re-run; Gold failures stop the run | `nb_04_data_quality_gx` |
| 8. Dashboard refresh | Refresh the PBIP in Power BI Desktop (Import from the Gold Parquet snapshot) | Direct Lake model reframes automatically after the Gold tables change |
| 9. Model refresh | Re-run notebooks 08-13 (features are point-in-time, so new history automatically feeds the seller/lane late-rate features); compare metrics against the previous MLflow runs | `nb_05_ml_late_delivery_mlflow` logs a new run to the same experiment |

## Tests (synthetic batches, never presented as the real drop)

`tests/test_late_data_drop.py` runs the pipeline in a sandbox copy and checks:

* an appended batch (a 50-row seller sample) that **updates** an existing seller (changed city) and **adds** a new
  seller is reflected in Silver (51 rows; the updated value wins) while Bronze keeps both versions;
* a batch with an **extra column** is accepted and the column appears in Bronze (schema drift handled);
* a batch **missing a contract column** is rejected and nothing is written.

## What to check when the real drop arrives

1. Ingestion report for the batch: every file `SUCCEEDED` / `SUCCEEDED_WITH_WARNINGS`, row counts reconciled.
2. Warnings: new columns (decide whether to model them), changed value domains (GX silver failures).
3. Overlap with existing keys (how many orders were updated vs new) - query `bronze_*` by `_batch_id`.
4. GX gold suites all pass; Power BI totals change by the expected amounts; RLS still filters correctly.
5. ML: retrain, compare with the logged runs; if the new data extends past August 2018, move the test window forward
   rather than reusing the old one.
6. Update the memo/deck numbers only from the re-generated result files.
