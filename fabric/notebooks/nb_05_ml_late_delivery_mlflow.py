# Fabric notebook source
# Track 5 (ML/DL) inside Fabric: late-delivery prediction with MLflow tracking to a Fabric ML experiment.
# MLflow is pre-configured in Fabric notebooks: mlflow.set_experiment() creates/uses the workspace
# ML Experiment item "olist-late-delivery-prediction"; registered models appear as ML Model items.

# CELL ********************
import importlib, json, os, site, subprocess, sys, traceback
from contextlib import contextmanager

LOG = "/lakehouse/default/Files/evidence/fabric_nb05_progress.log"
os.makedirs(os.path.dirname(LOG), exist_ok=True)
open(LOG, "w").close()

@contextmanager
def step(name):
    """Write each step and any traceback to the lakehouse: a scheduled run's failure reason does not include it."""
    with open(LOG, "a") as fh:
        fh.write(f"START {name}\n")
    try:
        yield
    except BaseException:
        with open(LOG, "a") as fh:
            fh.write(f"FAILED {name}\n{traceback.format_exc()}\n")
        raise
    with open(LOG, "a") as fh:
        fh.write(f"DONE {name}\n")

def pip_install(*args):
    """Install into this notebook's Python.  Fabric blocks the %pip magic in pipeline/job runs; a pip subprocess is
    allowed and, unlike the magic, fails loudly (pip's own error message ends up in the run's failure reason)."""
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"pip install {' '.join(args)} failed: " + r.stdout[-1500:] + " " + r.stderr[-2500:])
    if site.getusersitepackages() not in sys.path:      # pip may fall back to the user site-packages
        sys.path.append(site.getusersitepackages())
    importlib.invalidate_caches()

VERSIONS = {"python": sys.version.split()[0]}

def ensure(module, pinned, fallback=None, *extra):
    """Install the version pinned locally or, when it has no wheel for this Python, the fallback range; record the
    version used.  Packages preinstalled in the runtime are not trusted as they are: runtime 2.0 ships an old shap
    that fails to import with its NumPy 2."""
    try:
        pip_install("--only-binary=:all:", pinned, *extra)
        how = "installed (local pin)"
    except RuntimeError:
        if not fallback:
            raise
        pip_install("--only-binary=:all:", "--upgrade", fallback, *extra)
        how = f"installed ({fallback}; no {pinned} wheel for Python {VERSIONS['python']})"
    m = importlib.import_module(module)
    VERSIONS[module] = f"{m.__version__} - {how}"
    print(module, VERSIONS[module])

def save_versions(name):
    os.makedirs("/lakehouse/default/Files/evidence", exist_ok=True)
    with open(f"/lakehouse/default/Files/evidence/fabric_versions_{name}.json", "w") as fh:
        json.dump(VERSIONS, fh, indent=2)

with step("packages"):
    ensure("lightgbm", "lightgbm==4.5.0", "lightgbm>=4.5,<5")
    ensure("shap", "shap==0.46.0", "shap>=0.47")
    ensure("torch", "torch==2.4.1", "torch>=2.6", "--index-url", "https://download.pytorch.org/whl/cpu")
    import mlflow, pandas, sklearn
    VERSIONS.update(mlflow=mlflow.__version__, pandas=pandas.__version__, sklearn=sklearn.__version__)
    save_versions("nb_05_ml_late_delivery_mlflow")

# CELL ********************
import sys
sys.path.insert(0, "/lakehouse/default/Files/code")
import mlflow
with step("import olist"):
    from olist import cleaning, features, ml

# Fabric switches MLflow autologging on by default; it would log a run and a model for every fit inside the CV
# searches.  The package logs its runs explicitly, so autologging is switched off.
mlflow.autolog(disable=True)

# Read Silver from the lakehouse instead of local Delta folders
def load_silver_fabric(table):
    return spark.table(f"silver_{table}").toPandas()
cleaning.load_silver = load_silver_fabric
features.load_silver = load_silver_fabric

# CELL ********************
with step("build dataset"):
    ds = features.build_ml_dataset()
    print(ds.shape)
with step("train models"):
    out = ml.train_all(ds, use_mlflow=True, tracking_uri=None)   # None -> Fabric workspace MLflow
display(out["comparison"])
ctx = out["ctx"]

# CELL ********************
with step("shap"):
    shap_res = ml.run_shap(ctx, tracking_uri=None)

# CELL ********************
# Register the selected model in the Fabric model registry (ML Model item)
best = out["selected"]
run_id = out["results"][best]["mlflow_run_id"]  # model artifact logged under "model"
with step("register model"):
    mlflow.register_model(f"runs:/{run_id}/model", "olist-late-delivery-classifier")
print("registered", best, run_id)

# CELL ********************
# Keep the ML dataset as a lakehouse table (parquet with microsecond timestamps, which Spark reads)
import os
os.makedirs("/lakehouse/default/Files/data/ml", exist_ok=True)
ds.to_parquet("/lakehouse/default/Files/data/ml/ml_late_delivery_dataset.parquet", index=False,
              coerce_timestamps="us", allow_truncated_timestamps=True)
(spark.read.parquet("Files/data/ml/ml_late_delivery_dataset.parquet")
      .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("ml_late_delivery_dataset"))
