"""Late data drop mechanics, tested on an isolated copy of the pipeline (does not touch project data).

The instructor's real drop has not been released; this test only proves the mechanism: an appended batch with
(a) an updated version of an existing record, (b) a brand-new record and (c) an extra column (schema drift)
is ingested, de-duplicated 'latest batch wins' in Silver, and a batch missing a contract column is rejected.
"""
import shutil

import pandas as pd
import pytest

import olist.cleaning as cleaning
import olist.config as config
import olist.ingestion as ingestion


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    bronze, silver = tmp_path / "bronze", tmp_path / "silver"
    monkeypatch.setattr(ingestion, "BRONZE_DIR", bronze)
    monkeypatch.setattr(ingestion, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(ingestion, "EVIDENCE_DIR", tmp_path / "evidence")
    monkeypatch.setattr(cleaning, "BRONZE_DIR", bronze)
    monkeypatch.setattr(cleaning, "SILVER_DIR", silver)
    src = tmp_path / "initial"
    src.mkdir()
    sellers = pd.read_csv(config.RAW_DIR / "olist_sellers_dataset.csv", dtype=str).head(50)
    sellers.to_csv(src / "olist_sellers_dataset.csv", index=False)
    return tmp_path, sellers


def test_append_batch_latest_wins_and_drift(sandbox):
    tmp, sellers = sandbox
    rep = ingestion.run_ingestion(tmp / "initial", batch_id="b0_initial", mode="overwrite", tables=["sellers"])
    assert rep.loc[0, "status"] == "SUCCEEDED"
    drop = tmp / "drop1"
    drop.mkdir()
    upd = sellers.head(2).copy()
    upd.loc[upd.index[0], "seller_city"] = "updated city"
    new = upd.iloc[[1]].copy()
    new["seller_id"] = "ffffffffffffffffffffffffffffffff"
    batch = pd.concat([upd.iloc[[0]], new])
    batch["seller_tier"] = "gold"                 # schema drift: new column
    batch.to_csv(drop / "olist_sellers_dataset.csv", index=False)
    rep2 = ingestion.run_ingestion(drop, batch_id="b1_drop", mode="append", tables=["sellers"])
    assert rep2.loc[0, "status"] == "SUCCEEDED_WITH_WARNINGS"
    bronze = ingestion.read_delta(ingestion.BRONZE_DIR / "sellers")
    assert len(bronze) == 52 and "seller_tier" in bronze.columns
    silver = cleaning.clean_sellers(bronze)
    assert len(silver) == 51                       # 50 originals + 1 new, update de-duplicated
    s = silver.set_index("seller_id")
    assert s.loc[sellers.iloc[0]["seller_id"], "seller_city"] == "updated city"


def test_batch_missing_contract_column_is_rejected(sandbox):
    tmp, sellers = sandbox
    bad = tmp / "bad"
    bad.mkdir()
    sellers.drop(columns=["seller_state"]).to_csv(bad / "olist_sellers_dataset.csv", index=False)
    rep = ingestion.run_ingestion(bad, batch_id="bad", mode="append", tables=["sellers"])
    assert rep.loc[0, "status"] == "FAILED"
    assert "seller_state" in rep.loc[0, "errors"][0]
