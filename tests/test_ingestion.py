"""Bronze ingestion: completeness, contract and reconciliation."""
import pandas as pd
import pytest

from olist.config import BRONZE_DIR, RAW_DIR, SOURCE_FILES
from olist.ingestion import check_contract, count_csv_records, read_header
from olist.utils import read_delta


def test_all_nine_source_files_present():
    files = sorted(p.name for p in RAW_DIR.glob("*.csv"))
    assert len(SOURCE_FILES) == 9
    assert sorted(s["file"] for s in SOURCE_FILES.values()) == files


@pytest.mark.parametrize("table", list(SOURCE_FILES))
def test_bronze_row_count_matches_source(table):
    src = count_csv_records(RAW_DIR / SOURCE_FILES[table]["file"])
    bronze = read_delta(BRONZE_DIR / table)
    initial = bronze[bronze["_batch_id"] == "initial_load"]
    assert len(initial) == src


@pytest.mark.parametrize("table", list(SOURCE_FILES))
def test_bronze_keeps_raw_text_and_lineage(table):
    bronze = read_delta(BRONZE_DIR / table)
    for c in SOURCE_FILES[table]["columns"] + ["_batch_id", "_source_file", "_source_row", "_ingested_at"]:
        assert c in bronze.columns
    assert all(pd.api.types.is_string_dtype(bronze[c]) or bronze[c].dtype == object
               for c in SOURCE_FILES[table]["columns"])


def test_contract_detects_drift():
    expected = SOURCE_FILES["sellers"]["columns"]
    assert check_contract("sellers", expected)["missing_columns"] == []
    drift = check_contract("sellers", expected[:-1] + ["new_col"])
    assert drift["missing_columns"] == ["seller_state"]
    assert drift["extra_columns"] == ["new_col"]


def test_headers_match_contract():
    for table, spec in SOURCE_FILES.items():
        assert read_header(RAW_DIR / spec["file"]) == spec["columns"]


def test_ingestion_log_exists():
    """The log is append-only history (earlier failed attempts stay visible); the LATEST attempt per table must succeed."""
    log = read_delta(BRONZE_DIR / "_ingestion_log")
    latest = log.sort_values("started_at").groupby("table").tail(1)
    assert len(latest) == 9
    assert set(latest["status"]) <= {"SUCCEEDED", "SUCCEEDED_WITH_WARNINGS"}
