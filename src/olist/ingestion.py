"""Stage 1 - Bronze ingestion.

Local equivalent of the Fabric Data Factory pipeline `pl_ingest_olist_bronze`
(see fabric/pipelines).  Loads the nine Olist CSV files *as raw strings* into Delta
tables under data/bronze, adds lineage metadata columns, validates each file against the
source contract (schema-drift detection) and writes an ingestion report.

Design rules
* Bronze is immutable raw history: values are kept as text exactly as delivered (so e.g.
  zip prefixes are not silently re-typed); typing happens in Silver.
* Each run is a *batch* (`_batch_id`).  The initial load overwrites; later batches
  (late data drops) are appended, and new columns are merged (schema evolution).
* Missing contract columns are a hard failure for that file (the table is not loaded);
  extra columns are a warning (schema drift) and are carried through.
"""
from __future__ import annotations

import csv
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .config import BRONZE_DIR, EVIDENCE_DIR, RAW_DIR, REPORTS_DIR, SOURCE_FILES
from .utils import get_logger, read_delta, utc_now, write_delta, write_json

log = get_logger("ingestion")

META_COLS = ["_batch_id", "_source_file", "_source_row", "_ingested_at"]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def count_csv_records(path: Path) -> int:
    """Independent record count using the csv module (handles quoted multi-line fields)."""
    with open(path, newline="", encoding="utf-8-sig") as f:  # utf-8-sig strips a BOM (translation file has one)
        reader = csv.reader(f)
        next(reader)  # header
        return sum(1 for _ in reader)


def read_header(path: Path) -> list[str]:
    with open(path, newline="", encoding="utf-8-sig") as f:  # utf-8-sig strips a BOM (translation file has one)
        return next(csv.reader(f))


def check_contract(table: str, header: list[str]) -> dict:
    expected = SOURCE_FILES[table]["columns"]
    missing = [c for c in expected if c not in header]
    extra = [c for c in header if c not in expected]
    return {"missing_columns": missing, "extra_columns": extra,
            "order_matches": header[: len(expected)] == expected and not extra}


def ingest_file(table: str, path: Path, batch_id: str, mode: str) -> dict:
    spec = SOURCE_FILES[table]
    started = datetime.now(timezone.utc).isoformat(timespec="microseconds")  # orders batches precisely
    rec = {"table": f"bronze_{table}", "source_file": spec["file"], "batch_id": batch_id,
           "file_size_bytes": path.stat().st_size, "sha256": sha256_of(path),
           "started_at": started, "status": "FAILED", "errors": [], "warnings": []}
    with open(path, "rb") as fh:
        rec["utf8_bom"] = fh.read(3) == b"\xef\xbb\xbf"   # recorded: a BOM would otherwise corrupt the first column name
    if rec["utf8_bom"]:
        rec["warnings"].append("File starts with a UTF-8 byte-order mark (stripped when reading)")
    header = read_header(path)
    contract = check_contract(table, header)
    rec.update(contract)
    if contract["missing_columns"]:
        rec["errors"].append(f"Missing contract columns: {contract['missing_columns']}")
        log.error("%s: %s", table, rec["errors"][-1])
        rec["finished_at"] = utc_now()
        return rec
    if contract["extra_columns"]:
        rec["warnings"].append(f"Schema drift - new columns carried through: {contract['extra_columns']}")
        log.warning("%s: %s", table, rec["warnings"][-1])

    # Raw text load: only truly empty fields become NULL; nothing else is coerced.
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8-sig")
    rec["source_record_count"] = count_csv_records(path)
    rec["row_count"] = int(len(df))
    rec["column_count"] = int(df.shape[1])
    df["_batch_id"] = batch_id
    df["_source_file"] = spec["file"]
    df["_source_row"] = range(1, len(df) + 1)
    df["_ingested_at"] = started

    target = BRONZE_DIR / table
    if mode == "overwrite" or not target.exists():
        write_delta(df, target, mode="overwrite")
    else:
        write_delta(df, target, mode="append", schema_mode="merge")

    # Verify what landed in Bronze for this batch
    landed = read_delta(target)
    landed_batch = int((landed["_batch_id"] == batch_id).sum())
    rec["bronze_rows_for_batch"] = landed_batch
    rec["bronze_total_rows"] = int(len(landed))
    if landed_batch != rec["source_record_count"]:
        rec["errors"].append(
            f"Row count mismatch: source={rec['source_record_count']} bronze={landed_batch}")
    else:
        rec["status"] = "SUCCEEDED" if not rec["warnings"] else "SUCCEEDED_WITH_WARNINGS"
    rec["finished_at"] = utc_now()
    log.info("%s: %s rows=%s cols=%s status=%s", table, spec["file"], rec["row_count"],
             rec["column_count"], rec["status"])
    return rec


def run_ingestion(source_dir: Path = RAW_DIR, batch_id: str = "initial_load",
                  mode: str = "overwrite", tables: list[str] | None = None) -> pd.DataFrame:
    """Ingest every contract file found in `source_dir` into Bronze.

    mode="overwrite" for the initial full load, mode="append" for late data drops.
    Files absent from `source_dir` are reported as SKIPPED_NOT_PRESENT (never silently).
    """
    tables = tables or list(SOURCE_FILES)
    log.info("Ingestion batch=%s mode=%s source=%s", batch_id, mode, source_dir)
    results = []
    for table in tables:
        path = Path(source_dir) / SOURCE_FILES[table]["file"]
        if not path.exists():
            results.append({"table": f"bronze_{table}", "source_file": SOURCE_FILES[table]["file"],
                            "batch_id": batch_id, "status": "SKIPPED_NOT_PRESENT",
                            "errors": [], "warnings": ["file not present in this batch"],
                            "started_at": utc_now(), "finished_at": utc_now()})
            log.warning("%s: file not present in batch %s", table, batch_id)
            continue
        try:
            results.append(ingest_file(table, path, batch_id, mode))
        except Exception as exc:  # recorded, never swallowed silently
            log.exception("%s failed", table)
            results.append({"table": f"bronze_{table}", "source_file": SOURCE_FILES[table]["file"],
                            "batch_id": batch_id, "status": "FAILED", "errors": [repr(exc)],
                            "started_at": utc_now(), "finished_at": utc_now()})
    report = pd.DataFrame(results)
    _persist_report(report, batch_id)
    return report


def _persist_report(report: pd.DataFrame, batch_id: str) -> None:
    out_dir = REPORTS_DIR / "data_quality"
    out_dir.mkdir(parents=True, exist_ok=True)
    flat = report.copy()
    for c in ("errors", "warnings", "missing_columns", "extra_columns"):
        if c in flat:
            flat[c] = flat[c].apply(lambda v: "; ".join(map(str, v)) if isinstance(v, list) else v)
    flat.to_csv(out_dir / f"ingestion_report_{batch_id}.csv", index=False)
    write_json(report.to_dict(orient="records"), EVIDENCE_DIR / "ingestion" / f"ingestion_report_{batch_id}.json")
    # Append to a persistent Bronze ingestion log (audit trail across batches)
    log_path = BRONZE_DIR / "_ingestion_log"
    log_df = flat.astype(str)
    write_delta(log_df, log_path, mode="append" if log_path.exists() else "overwrite",
                schema_mode="merge" if log_path.exists() else None)
