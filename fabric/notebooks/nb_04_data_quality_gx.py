# Fabric notebook source
# Great Expectations validation of Silver and Gold inside Fabric.  Re-uses the tested suites in src/olist/quality.py,
# uploaded to the lakehouse at Files/code/olist (deploy script does this).  Results -> table dq_gx_results.

# CELL ********************
import importlib, json, os, site, subprocess, sys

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

ensure("great_expectations", "great_expectations==1.3.5", "great_expectations>=1.3.5,<2")
import pandas
VERSIONS["pandas"] = pandas.__version__
save_versions("nb_04_data_quality_gx")

# CELL ********************
import sys
sys.path.insert(0, "/lakehouse/default/Files/code")
import pandas as pd
from olist import quality

silver_names = ["customers", "sellers", "geolocation", "zip_centroids", "orders", "order_items", "order_payments",
                "order_reviews", "products", "category_translation"]
gold_names = ["dim_date", "dim_customer", "dim_seller", "dim_product", "fact_orders", "fact_order_items"]
silver = {n: spark.table(f"silver_{n}").toPandas() for n in silver_names}
gold = {n: spark.table(n).toPandas() for n in gold_names}

# CELL ********************
# The GX file context goes to the driver's local disk (many small files; the lakehouse mount is not needed for it).
# The result tables (reports/data_quality/*) are written under the lakehouse Files and persisted as a Delta table.
from pathlib import Path
quality.PROJECT_ROOT = Path("/tmp/olist_gx")
res = quality.run_quality(silver, gold)
res["run_at"] = pd.Timestamp.utcnow().isoformat()
spark.createDataFrame(res.astype(str)).write.mode("append").option("mergeSchema", "true").saveAsTable("dq_gx_results")
display(res.groupby(["layer", "suite"])["success"].agg(["count", "sum"]))
assert res.loc[res["layer"] == "gold", "success"].all(), "Gold-layer expectations failed"
