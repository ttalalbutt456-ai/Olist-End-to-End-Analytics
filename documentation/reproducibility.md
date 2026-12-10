# Reproducibility

Everything in `reports/`, `artifacts/` and `evidence/` is produced by the commands below from the raw Kaggle files.
Random seeds are fixed (`RANDOM_SEED = 42` in `src/olist/config.py`; NumPy, PyTorch and LightGBM seeds are set in
`src/olist/ml.py`).  Timings and versions recorded during the actual runs are in `evidence/execution_logs/`.

## 1. Environment (Windows 11, Python 3.11)

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install torch==2.4.1 --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python.exe -m ipykernel install --user --name olist-venv --display-name "Python (olist-venv)"
```

**Low disk space on C: (what was actually done on the student's machine).** The first PyTorch install failed with
`OSError: [Errno 28] No space left on device` (C: had ~0.2 GB free; log kept in `evidence/execution_logs/`).  PyTorch
was therefore installed into a folder on drive D: and linked into the venv with a `.pth` file:

```powershell
$env:TMP = "D:\olist-analytics-ext\tmp"; $env:TEMP = $env:TMP
.venv\Scripts\python.exe -m pip install --no-cache-dir --target D:\olist-analytics-ext\site-packages torch==2.4.1 --index-url https://download.pytorch.org/whl/cpu
Set-Content -Encoding ascii .venv\Lib\site-packages\olist_ext.pth "D:\olist-analytics-ext\site-packages"
.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.__file__)"
```

On a machine with enough space the plain `pip install torch==2.4.1 ...` line above is all that is needed.

The exact package set that produced the submitted results is frozen in `evidence/execution_logs/pip_freeze.txt`.
`great_expectations==1.3.5` requires `pandas<2.2`, which is why pandas is pinned to 2.1.4.

## 2. Data

```powershell
.venv\Scripts\python.exe download_data.py
```

Downloads `olistbr/brazilian-ecommerce` from the public Kaggle endpoint (no account needed) and verifies the SHA-256
checksum of the archive and of each of the 9 CSV files recorded on 2026-12-07.  A changed upstream file stops the run.

## 3. Pipeline and analysis (run in this order)

| Step | Command | Output |
|---|---|---|
| Bronze → Silver → Gold → GX | `.venv\Scripts\python.exe run_pipeline.py` | `data/bronze|silver|gold` (Delta), `data/gold/powerbi/*.parquet`, `reports/data_quality/` |
| EDA + statistics + ML + SHAP + diagrams | `.venv\Scripts\python.exe notebooks\build_notebooks.py` | 13 executed notebooks in `notebooks/`, plots in `artifacts/plots/`, results in `reports/` |
| Tests | `.venv\Scripts\python.exe -m pytest -q` | `evidence/execution_logs/pytest_*.txt` |
| Power BI model + report | see `powerbi/README.md` | `powerbi/OlistAnalytics/*.pbip` |

The notebooks call the functions in `src/olist/`; the notebooks and the command-line pipeline therefore produce
identical tables.  MLflow runs are written to `artifacts/experiment_tracking/mlruns` (view with
`.venv\Scripts\mlflow.exe ui --backend-store-uri artifacts/experiment_tracking/mlruns`).

## 4. Late data drop

```powershell
# copy the drop's CSV files (any subset of the 9, original file names) to data\incoming\<drop_id>\
.venv\Scripts\python.exe run_pipeline.py --batch data\incoming\<drop_id>
.venv\Scripts\python.exe notebooks\build_notebooks.py
```

The batch is appended to Bronze with its own `_batch_id`; Silver/Gold are rebuilt ("latest batch wins" per business
key); GX suites re-run; the Power BI model is refreshed and the ML notebook re-trained.  See `architecture.md` §4.

## 5. Microsoft Fabric

`fabric/deploy/deploy_fabric.py` creates the lakehouse, uploads the CSVs and code, creates the five notebooks and the
pipeline, optionally runs them, then deploys the Direct Lake semantic model and the report.  It needs `az login` with a
Microsoft Entra work/school account that has Fabric capacity (trial is enough).  No secrets are stored; tokens are
short-lived Azure CLI tokens.  It was run on the student's trial capacity; the exact commands, including the status
and reconciliation scripts (`fabric_status.py`, `fabric_reconcile.py`), are in `fabric_deployment.md` section 4.

## 6. What can differ between runs

* LightGBM and PyTorch on CPU are deterministic with fixed seeds and thread counts on the same machine; small
  floating-point differences can appear on other CPUs/BLAS builds.
* Timing numbers (pipeline duration, DAX query times) depend on the machine and are reported with the hardware they
  were measured on.
* `_ingested_at` / `_silver_loaded_at` timestamps change on every run by design.
