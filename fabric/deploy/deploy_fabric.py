"""Deploy the Olist solution to a Microsoft Fabric workspace through the public REST APIs.

Prerequisites (student): a work/school account with Fabric (trial) capacity, `az login`, and a workspace
(or a capacity to create one in).  Tokens come from the Azure CLI - nothing is stored in the repo.

    python fabric/deploy/deploy_fabric.py --workspace-name "Olist Analytics" [--capacity-id <id>] [--run [all|ml|model]]

--run all   : run the pipeline, then (if it completed) the ML notebook, then refresh the model and run a check query
--run ml    : run the ML notebook, then the model check (pipeline already run)
--run model : only refresh the Direct Lake model and run the check query

Steps: lakehouse -> upload 9 CSVs + code to OneLake -> notebooks -> pipeline -> (optional) run pipeline and
ML notebook -> Direct Lake semantic model -> report -> (with --run) refresh the model and run a check query.
Every created item id is written to fabric/deploy/deployment.json; run results go to evidence/fabric/.
Re-running is safe: existing items are updated in place and files already in OneLake with the same size are skipped.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
API = "https://api.fabric.microsoft.com/v1"
PBI = "https://api.powerbi.com/v1.0/myorg"
ONELAKE = "https://onelake.dfs.fabric.microsoft.com"
LAKEHOUSE = "lh_olist"
NOTEBOOKS = ["nb_01_bronze_audit", "nb_02_silver_cleaning", "nb_03_gold_star_schema", "nb_04_data_quality_gx",
             "nb_05_ml_late_delivery_mlflow"]
STATE = Path(__file__).with_name("deployment.json")
EVIDENCE = ROOT / "evidence" / "fabric"
CHECK_DAX = """EVALUATE ROW (
    "Total Revenue", [Total Revenue], "Total Orders", [Total Orders], "Delivered Orders", [Delivered Orders],
    "Late Delivery Rate", [Late Delivery Rate], "Average Review Score", [Average Review Score] )"""


def token(resource: str) -> str:
    out = subprocess.run(["az", "account", "get-access-token", "--resource", resource, "--query", "accessToken", "-o", "tsv"],
                         capture_output=True, text=True, shell=sys.platform == "win32")
    if out.returncode != 0:
        raise SystemExit(f"az token failed - run `az login` first.\n{out.stderr}")
    return out.stdout.strip()


class Fabric:
    def __init__(self):
        self.h = {"Authorization": f"Bearer {token('https://api.fabric.microsoft.com')}", "Content-Type": "application/json"}
        self.sh = {"Authorization": f"Bearer {token('https://storage.azure.com')}"}

    def call(self, method, path, body=None, ok=(200, 201, 202)):
        r = requests.request(method, f"{API}{path}", headers=self.h, json=body, timeout=120)
        if r.status_code not in ok:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:800]}")
        if r.status_code == 202 and "Location" in r.headers:          # long-running operation
            loc = r.headers["Location"]
            while True:
                time.sleep(int(r.headers.get("Retry-After", 3)))
                p = requests.get(loc, headers=self.h, timeout=60)
                st = p.json().get("status") if p.content else None
                if st in ("Succeeded", None) or p.status_code == 200 and st is None:
                    res = requests.get(loc + "/result", headers=self.h, timeout=60)
                    return res.json() if res.content and res.status_code == 200 else p.json()
                if st in ("Failed", "Cancelled"):
                    raise RuntimeError(f"LRO failed: {p.text[:800]}")
        return r.json() if r.content else {}

    # ------------------------------------------------------------------ workspace / items
    def workspace(self, name, capacity_id=None):
        for w in self.call("GET", "/workspaces")["value"]:
            if w["displayName"] == name:
                return w["id"]
        body = {"displayName": name, **({"capacityId": capacity_id} if capacity_id else {})}
        return self.call("POST", "/workspaces", body)["id"]

    def item(self, ws, kind, name, definition=None, extra=None):
        for it in self.call("GET", f"/workspaces/{ws}/{kind}")["value"]:
            if it["displayName"] == name:
                if definition:
                    self.call("POST", f"/workspaces/{ws}/{kind}/{it['id']}/updateDefinition", {"definition": definition})
                return it["id"]
        body = {"displayName": name, **(extra or {})}
        if definition:
            body["definition"] = definition
        return self.call("POST", f"/workspaces/{ws}/{kind}", body)["id"]

    def run_job(self, ws, item_id, job_type, params=None, timeout_s=3600):
        r = requests.post(f"{API}/workspaces/{ws}/items/{item_id}/jobs/instances?jobType={job_type}", headers=self.h,
                          json={"executionData": {"parameters": params}} if params else None, timeout=60)
        if r.status_code != 202:
            raise RuntimeError(f"job start failed {r.status_code}: {r.text[:500]}")
        loc, polls = r.headers["Location"], 0
        while polls * 15 < timeout_s:            # counts polls, not wall time: a laptop that sleeps must not time out
            time.sleep(15)
            try:
                g = requests.get(loc, headers=self.h, timeout=60)
            except requests.exceptions.ConnectionError as e:   # transient network reset: poll again
                print("  job", job_type, "status poll failed, retrying:", str(e)[:120], flush=True)
                continue
            if g.status_code == 401:             # access tokens last about an hour; renew and poll again
                self.h["Authorization"] = f"Bearer {token('https://api.fabric.microsoft.com')}"
                continue
            polls += 1
            j = g.json() if g.content else {}
            print("  job", job_type, j.get("status") or f"HTTP {g.status_code}: {g.text[:200]}", flush=True)
            if j.get("status") in ("Completed", "Failed", "Cancelled", "Deduped"):
                return j
        raise TimeoutError(job_type)

    # ------------------------------------------------------------------ OneLake
    def upload(self, ws, lh, rel_path, data: bytes) -> bool:
        url = f"{ONELAKE}/{ws}/{lh}/{rel_path}"
        head = requests.head(url, headers=self.sh, timeout=60)
        if head.status_code == 200 and int(head.headers.get("Content-Length", -1)) == len(data):
            return False                                          # already there with the same size
        requests.put(url + "?resource=file", headers=self.sh, timeout=120).raise_for_status()
        pos, chunk = 0, 4 * 1024 * 1024
        while pos < len(data):
            part = data[pos:pos + chunk]
            requests.patch(f"{url}?action=append&position={pos}", headers=self.sh, data=part, timeout=300).raise_for_status()
            pos += len(part)
        requests.patch(f"{url}?action=flush&position={pos}", headers=self.sh, timeout=120).raise_for_status()
        return True

    def sync_sql_endpoint(self, ws, sql_id) -> str:
        """Ask the lakehouse SQL analytics endpoint to pick up newly written Delta tables (Direct Lake reads through it)."""
        try:
            self.call("POST", f"/workspaces/{ws}/sqlEndpoints/{sql_id}/refreshMetadata", {})
            return "Succeeded"
        except Exception as e:  # report, do not stop: the endpoint also syncs on its own after a few minutes
            return f"not confirmed: {str(e)[:200]}"

    # ------------------------------------------------------------------ Power BI REST (semantic model)
    def refresh_and_check(self, ws, model_id) -> dict:
        h = {"Authorization": f"Bearer {token('https://analysis.windows.net/powerbi/api')}", "Content-Type": "application/json"}
        out = {}
        r = requests.post(f"{PBI}/groups/{ws}/datasets/{model_id}/refreshes", headers=h, json={"type": "full"}, timeout=60)
        out["refresh_request_status"] = r.status_code
        if r.status_code == 202:
            for _ in range(120):
                time.sleep(10)
                last = requests.get(f"{PBI}/groups/{ws}/datasets/{model_id}/refreshes?$top=1", headers=h, timeout=60).json()
                st = last["value"][0] if last.get("value") else {}
                if st.get("status") not in (None, "Unknown", "NotStarted", "InProgress"):
                    print("  model refresh", st.get("status"), flush=True)
                    out["refresh"] = st
                    break
        q = requests.post(f"{PBI}/groups/{ws}/datasets/{model_id}/executeQueries", headers=h, timeout=120,
                          json={"queries": [{"query": CHECK_DAX}], "serializerSettings": {"includeNulls": True}})
        out["check_query_status"] = q.status_code
        out["check_query"] = q.json() if q.headers.get("Content-Type", "").startswith("application/json") else q.text[:800]
        return out


def b64(s: str | bytes) -> str:
    return base64.b64encode(s.encode("utf-8") if isinstance(s, str) else s).decode()


def notebook_ipynb(py_path: Path, ws: str, lh: str) -> str:
    """Convert a '# Fabric notebook source' file (cells separated by '# CELL' markers) into ipynb JSON."""
    src = py_path.read_text(encoding="utf-8")
    pieces = re.split(r"^# (PARAMETERS CELL|CELL) \*+.*$", src, flags=re.M)
    cells = []
    for marker, body in zip(pieces[1::2], pieces[2::2]):
        cell = {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                "source": body.strip("\n").splitlines(keepends=True)}
        if marker.startswith("PARAMETERS"):
            cell["metadata"] = {"tags": ["parameters"]}
        cells.append(cell)
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": cells,
          "metadata": {"language_info": {"name": "python"},
                       "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": lh, "default_lakehouse_name": LAKEHOUSE,
                                                      "default_lakehouse_workspace_id": ws}}}}
    return json.dumps(nb)


def tmdl_parts(folder: Path, replacements: dict) -> list[dict]:
    parts = []
    for f in sorted(folder.rglob("*")):
        if f.is_file():
            text = f.read_text(encoding="utf-8")
            for k, v in replacements.items():
                text = text.replace(k, v)
            parts.append({"path": f.relative_to(folder).as_posix(), "payload": b64(text), "payloadType": "InlineBase64"})
    return parts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace-name", required=True)
    ap.add_argument("--capacity-id")
    ap.add_argument("--run", nargs="?", const="all", choices=["all", "ml", "model"],
                    help="after deploying: all = pipeline + ML notebook + model check; ml = ML notebook + model check; "
                         "model = model check only")
    a = ap.parse_args()
    f = Fabric()
    state = {"workspace_name": a.workspace_name}
    ws = state["workspace_id"] = f.workspace(a.workspace_name, a.capacity_id)
    lh = state["lakehouse_id"] = f.item(ws, "lakehouses", LAKEHOUSE)
    print("workspace", ws, "lakehouse", lh)

    raw = ROOT / "data" / "raw" / "csv"
    for csv in sorted(raw.glob("*.csv")):
        done = f.upload(ws, lh, f"Files/landing/olist/initial_load/{csv.name}", csv.read_bytes())
        print("upload" if done else "already in OneLake", csv.name, flush=True)
    for py in sorted((ROOT / "src" / "olist").glob("*.py")):
        f.upload(ws, lh, f"Files/code/olist/{py.name}", py.read_bytes())

    ids = {}
    for nb in NOTEBOOKS:
        nb_json = notebook_ipynb(ROOT / "fabric" / "notebooks" / f"{nb}.py", ws, lh)
        ids[nb] = f.item(ws, "notebooks", nb, {"format": "ipynb", "parts": [
            {"path": "notebook-content.ipynb", "payload": b64(nb_json), "payloadType": "InlineBase64"}]})
    state["notebooks"] = ids
    print("notebooks", ids, flush=True)

    pipe = (ROOT / "fabric" / "pipelines" / "pl_ingest_olist_bronze" / "pipeline-content.json").read_text(encoding="utf-8")
    for k, v in {"{{WORKSPACE_ID}}": ws, "{{LAKEHOUSE_ID}}": lh, "{{NB_BRONZE_AUDIT_ID}}": ids["nb_01_bronze_audit"],
                 "{{NB_SILVER_ID}}": ids["nb_02_silver_cleaning"], "{{NB_GOLD_ID}}": ids["nb_03_gold_star_schema"],
                 "{{NB_QUALITY_ID}}": ids["nb_04_data_quality_gx"]}.items():
        pipe = pipe.replace(k, v)
    state["pipeline_id"] = pid = f.item(ws, "dataPipelines", "pl_ingest_olist_bronze", {"parts": [
        {"path": "pipeline-content.json", "payload": b64(pipe), "payloadType": "InlineBase64"}]})
    STATE.write_text(json.dumps(state, indent=2))

    if a.run == "all":
        state["pipeline_run"] = f.run_job(ws, pid, "Pipeline")
        STATE.write_text(json.dumps(state, indent=2))
        print("pipeline run", state["pipeline_run"].get("status"), flush=True)
    if a.run == "ml" or (a.run == "all" and state["pipeline_run"].get("status") == "Completed"):
        state["ml_run"] = f.run_job(ws, ids["nb_05_ml_late_delivery_mlflow"], "RunNotebook", timeout_s=7200)
        print("ML notebook run", state["ml_run"].get("status"), flush=True)
        STATE.write_text(json.dumps(state, indent=2))

    props = f.call("GET", f"/workspaces/{ws}/lakehouses/{lh}")["properties"]["sqlEndpointProperties"]
    sm_dir = ROOT / "fabric" / "semantic_model" / "OlistAnalytics.SemanticModel"
    sm_parts = tmdl_parts(sm_dir, {"{{SQL_ENDPOINT}}": props["connectionString"], "{{SQL_ENDPOINT_ID}}": props["id"]})
    state["semantic_model_id"] = smid = f.item(ws, "semanticModels", "OlistAnalytics", {"parts": sm_parts})
    rep_dir = ROOT / "powerbi" / "OlistAnalytics" / "OlistAnalytics.Report"
    parts = [p for p in tmdl_parts(rep_dir, {}) if p["path"] != "definition.pbir"]
    # live connection to the deployed semantic model (the service requires the full byConnection object)
    parts.append({"path": "definition.pbir", "payloadType": "InlineBase64", "payload": b64(json.dumps({
        "version": "4.0", "datasetReference": {"byConnection": {
            "connectionString": f"Data Source=powerbi://api.powerbi.com/v1.0/myorg/{a.workspace_name};"
                                f"Initial Catalog=OlistAnalytics;Integrated Security=ClaimsToken",
            "pbiServiceModelId": None, "pbiModelVirtualServerName": "sobe_wowvirtualserver",
            "pbiModelDatabaseName": smid, "name": "EntityDataSource", "connectionType": "pbiServiceXmlaStyleLive"}}}))})
    state["report_id"] = f.item(ws, "reports", "Olist Analytics Report", {"parts": parts})
    STATE.write_text(json.dumps(state, indent=2))
    if a.run:
        state["sql_endpoint_sync"] = f.sync_sql_endpoint(ws, props["id"])
        print("SQL endpoint metadata sync", state["sql_endpoint_sync"], flush=True)
        check = f.refresh_and_check(ws, smid)
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / "direct_lake_refresh_and_check.json").write_text(json.dumps(check, indent=2), encoding="utf-8")
        state["model_check"] = {k: v for k, v in check.items() if k != "check_query"}
    for k in ("pipeline_run", "ml_run"):
        if k in state:
            EVIDENCE.mkdir(parents=True, exist_ok=True)
            (EVIDENCE / f"{k}.json").write_text(json.dumps(state[k], indent=2), encoding="utf-8")
    STATE.write_text(json.dumps(state, indent=2))
    print(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
