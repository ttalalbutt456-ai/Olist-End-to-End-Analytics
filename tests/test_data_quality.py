"""Great Expectations results: every expectation recorded; failures must be documented findings."""
import json

import pandas as pd

from olist.config import REPORTS_DIR



def test_gx_results_exist():
    res = pd.read_csv(REPORTS_DIR / "data_quality" / "gx_validation_results.csv")
    assert len(res) >= 60
    assert set(res["layer"]) == {"silver", "gold"}


def test_gold_suites_all_pass():
    res = pd.read_csv(REPORTS_DIR / "data_quality" / "gx_validation_results.csv")
    gold = res[res["layer"] == "gold"]
    assert gold["success"].all(), gold[~gold["success"]][["suite", "expectation", "column"]]


def test_silver_failures_are_documented():
    res = pd.read_csv(REPORTS_DIR / "data_quality" / "gx_validation_results.csv")
    failed = res[(res["layer"] == "silver") & (~res["success"])]
    doc = (REPORTS_DIR.parent / "documentation" / "data_quality_report.md").read_text(encoding="utf-8")
    for _, r in failed.iterrows():
        assert f"{r['suite']}" in doc and str(r["column"]) in doc, f"undocumented failure {r['suite']} {r['column']}"


def test_summary_consistent():
    s = json.loads((REPORTS_DIR / "data_quality" / "gx_validation_summary.json").read_text())
    assert s["passed"] + s["failed"] == s["total_expectations"]
