"""Offline checks of the Fabric artefacts (pipeline JSON, notebook conversion, Direct Lake model).

These do not call Fabric; they guard the fixes made during the first real deployment (see fabric_deployment.md).
"""
import json
import re
import sys

import pytest

from conftest import ROOT

FABRIC = ROOT / "fabric"
sys.path.insert(0, str(FABRIC / "deploy"))


def _pipeline():
    return json.loads((FABRIC / "pipelines" / "pl_ingest_olist_bronze" / "pipeline-content.json").read_text(encoding="utf-8"))


def test_pipeline_activity_graph():
    acts = {a["name"]: a for a in _pipeline()["properties"]["activities"]}
    assert list(acts) == ["ForEach source file", "Bronze audit and ingestion log", "Silver cleaning",
                          "Gold star schema", "Data quality validation (GX)"]
    for prev, nxt in zip(list(acts)[:-1], list(acts)[1:]):
        assert acts[nxt]["dependsOn"] == [{"activity": prev, "dependencyConditions": ["Succeeded"]}]
    assert len(_pipeline()["properties"]["parameters"]["sourceFiles"]["defaultValue"]) == 9


def test_pipeline_copy_adds_lineage_columns():
    copy = _pipeline()["properties"]["activities"][0]["typeProperties"]["activities"][0]
    names = [c["name"] for c in copy["typeProperties"]["source"]["additionalColumns"]]
    assert names == ["_batch_id", "_source_file", "_ingested_at"]


def test_gx_activity_allows_inline_pip():
    # Fabric disables %pip in pipeline-run notebooks unless this parameter is set (first deployment failed on it)
    gx = [a for a in _pipeline()["properties"]["activities"] if a["name"] == "Data quality validation (GX)"][0]
    assert gx["typeProperties"]["parameters"]["_inlineInstallationEnabled"] == {"value": True, "type": "bool"}


@pytest.mark.parametrize("nb", sorted((FABRIC / "notebooks").glob("nb_*.py")), ids=lambda p: p.stem)
def test_notebook_converts_to_ipynb(nb):
    pytest.importorskip("requests")
    from deploy_fabric import notebook_ipynb
    doc = json.loads(notebook_ipynb(nb, "ws-id", "lh-id"))
    assert doc["nbformat"] == 4 and doc["cells"], "no cells"
    assert doc["metadata"]["dependencies"]["lakehouse"]["default_lakehouse_name"] == "lh_olist"
    for cell in doc["cells"]:
        compile("".join(line for line in cell["source"] if not line.lstrip().startswith(("%", "!"))), nb.name, "exec")


def test_direct_lake_partitions():
    tables = FABRIC / "semantic_model" / "OlistAnalytics.SemanticModel" / "definition" / "tables"
    entity = 0
    for f in tables.glob("*.tmdl"):
        text = f.read_text(encoding="utf-8")
        if "= entity" in text:
            entity += 1
            assert "mode: directLake" in text and "schemaName: dbo" in text, f.name
            assert re.search(r"entityName: " + re.escape(f.stem), text), f.name
    assert entity == 7  # 6 star-schema tables + the RLS mapping table; _Measures is a calculated table
