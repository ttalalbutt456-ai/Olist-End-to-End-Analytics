"""Command-line entry point for the data pipeline (local equivalent of the Fabric pipeline).

Usage
    python run_pipeline.py                 # full load: ingest -> profile -> silver -> gold -> validate
    python run_pipeline.py --batch <dir>   # late data drop: append batch, rebuild silver/gold, revalidate
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from olist import cleaning, gold, ingestion, profiling, quality  # noqa: E402
from olist.config import RAW_DIR  # noqa: E402
from olist.utils import get_logger, write_json  # noqa: E402
from olist.config import EVIDENCE_DIR  # noqa: E402

log = get_logger("pipeline")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=Path, help="folder holding a late data drop (any subset of the 9 CSVs)")
    ap.add_argument("--batch-id", default=None)
    ap.add_argument("--skip-profile", action="store_true")
    args = ap.parse_args()

    timings = {}
    t0 = time.perf_counter()
    if args.batch:
        batch_id = args.batch_id or args.batch.name
        rep = ingestion.run_ingestion(args.batch, batch_id=batch_id, mode="append")
    else:
        batch_id = args.batch_id or "initial_load"
        rep = ingestion.run_ingestion(RAW_DIR, batch_id=batch_id, mode="overwrite")
    timings["ingest_s"] = round(time.perf_counter() - t0, 1)
    failed = rep[rep["status"] == "FAILED"]
    if len(failed):
        log.error("Ingestion failures - stopping: %s", failed["table"].tolist())
        return 1

    if not args.skip_profile:
        t = time.perf_counter(); profiling.run_profiling(); timings["profile_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter(); silver = cleaning.run_cleaning(); timings["silver_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter(); g = gold.run_gold(); timings["gold_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter(); res = quality.run_quality(silver, g); timings["validate_s"] = round(time.perf_counter() - t, 1)
    timings["total_s"] = round(time.perf_counter() - t0, 1)
    n_fail = int((~res["success"]).sum())
    write_json({"batch_id": batch_id, "timings": timings, "gx_expectations": len(res), "gx_failed": n_fail},
               EVIDENCE_DIR / "execution_logs" / f"pipeline_run_{batch_id}.json")
    log.info("Pipeline finished batch=%s timings=%s gx_failed=%d", batch_id, timings, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
