# Architecture

![Architecture](../artifacts/plots/diagrams/architecture.png)

## 1. Medallion layers

| Layer | Fabric artefact | Local equivalent | Contents and rules |
|---|---|---|---|
| Landing | Lakehouse `lh_olist` → `Files/landing/olist/<batch>/` | `data/raw/csv/` | The 9 Olist CSV files exactly as downloaded from Kaggle. One sub-folder per batch (initial load, late data drops). |
| **Bronze** | Delta tables `bronze_<table>` written by the Data Factory pipeline `pl_ingest_olist_bronze` (ForEach over a file list → Copy activity → Lakehouse table) | `data/bronze/<table>` (Delta, written by `src/olist/ingestion.py`) | Raw values as **text**, plus lineage columns `_batch_id`, `_source_file`, `_source_row` (local) and `_ingested_at`. Each file is checked against a column contract; reconciliation of row counts against an independent count is written to `bronze_ingestion_log` / `data/bronze/_ingestion_log`. Bronze is append-only history and is never modified. |
| **Silver** | `silver_<table>` written by notebook `nb_02_silver_cleaning` (PySpark) | `data/silver/<table>` (`src/olist/cleaning.py`, pandas) | Typed, standardised, de-duplicated ("latest batch wins") tables with `dq_*` quality flags. Validated by Great Expectations suites (`nb_04_data_quality_gx` / `src/olist/quality.py`). |
| **Gold** | `dim_*`, `fact_*`, `security_user_region` written by `nb_03_gold_star_schema` | `data/gold/<table>` (Delta) + `data/gold/powerbi/*.parquet` | Star schema consumed by Power BI (Direct Lake in Fabric, Import locally), the statistical analysis and the ML feature pipeline. |

Why medallion: each layer has one responsibility (land / standardise / model).  Bronze keeps the original evidence so any
Silver/Gold rule can be changed and replayed; Silver isolates data-quality logic from business modelling; Gold is shaped for
consumption (star schema, surrogate keys) so the semantic model stays simple and fast.

## 2. Orchestration (Fabric)

`pl_ingest_olist_bronze` (fabric/pipelines/pl_ingest_olist_bronze/pipeline-content.json)

1. **ForEach source file** (parameter `sourceFiles`, 9 entries, batch count 4) → **Copy** DelimitedText from
   `Files/<batchFolder>/<file>` to Lakehouse table `<table>`; additional columns `_batch_id`, `_source_file`, `_ingested_at`.
   `loadMode` = `Overwrite` (initial load) or `Append` (late data drop).
2. **nb_01_bronze_audit** – reconciles Bronze rows for the batch against an independent Spark count of the CSV, checks the
   column contract, appends to `bronze_ingestion_log`, fails the pipeline on any mismatch.
3. **nb_02_silver_cleaning** → **nb_03_gold_star_schema** → **nb_04_data_quality_gx** (fails the run if a Gold expectation fails).

`nb_05_ml_late_delivery_mlflow` trains the Track-5 models with the workspace MLflow (experiment item
`olist-late-delivery-prediction`, model registry item `olist-late-delivery-classifier`).

Deployment of all items is scripted with the Fabric REST API: `fabric/deploy/deploy_fabric.py`.  It was deployed and run on the student's Fabric trial capacity; results and the comparison with the
local run are in `fabric_deployment.md`.

## 3. Semantic layer

* Model generated as TMDL from the Gold schemas (`powerbi/tools/build_semantic_model.py`, spec in `model_spec.py`).
* Two storage modes from one spec: **Direct Lake** over the lakehouse SQL endpoint (Fabric, `fabric/semantic_model`) and
  **Import** from the Gold Parquet snapshot (local Power BI Desktop, `powerbi/OlistAnalytics`).
* Relationships: single-direction many-to-one from both facts to the shared dimensions; `fact_orders[delivered_date_key]`
  is an inactive role-playing relationship to `dim_date`.
* Row-level security on `dim_customer[customer_region]` (5 static regional roles + 1 dynamic role driven by
  `security_user_region` and `USERPRINCIPALNAME()`); the filter propagates to both fact tables.

## 4. Late data drop handling (weeks 6-7)

* Land the instructor's files in `Files/landing/olist/<drop_id>/` (Fabric) or `data/incoming/<drop_id>/` (local).
* Run the pipeline with `batchFolder=<drop_id>`, `batchId=<drop_id>`, `loadMode=Append`
  (local: `python run_pipeline.py --batch data/incoming/<drop_id>`).
* Contract check: missing columns → that file fails (nothing written); new columns → accepted and merged (schema
  evolution), reported as `SUCCEEDED_WITH_WARNINGS`.
* Silver is rebuilt from all Bronze batches; when a business key appears in several batches the most recent version wins.
* Gold, GX validation, semantic-model refresh (Direct Lake reframes automatically) and the ML notebook are re-run.
* The mechanism is unit-tested (`tests/test_late_data_drop.py`); validation against the real drop is pending its release.

## 5. Security and secrets

No credentials are stored in the repository.  Fabric deployment obtains short-lived tokens from the Azure CLI at run time;
`.env.example` lists the non-secret settings.  RLS test identities use the reserved `.example` domain.
