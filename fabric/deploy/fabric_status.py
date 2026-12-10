"""Read-only status report of the deployed Fabric workspace (items, pipeline activity runs, lakehouse tables).

    python fabric/deploy/fabric_status.py [--out evidence/fabric/fabric_status.json]

Uses the ids in fabric/deploy/deployment.json and tokens from the Azure CLI (`az login`); changes nothing.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from deploy_fabric import API, STATE, token


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    st = json.loads(STATE.read_text())
    ws, pid, lh = st["workspace_id"], st["pipeline_id"], st["lakehouse_id"]
    h = {"Authorization": f"Bearer {token('https://api.fabric.microsoft.com')}", "Content-Type": "application/json"}
    get = lambda path: requests.get(f"{API}{path}", headers=h, timeout=60).json()  # noqa: E731
    out = {"items": [{"type": i["type"], "name": i["displayName"]} for i in get(f"/workspaces/{ws}/items")["value"]]}

    runs = sorted(get(f"/workspaces/{ws}/items/{pid}/jobs/instances").get("value", []),
                  key=lambda r: r.get("startTimeUtc") or "", reverse=True)          # latest run first
    out["pipeline_runs"] = [{k: r.get(k) for k in ("id", "status", "startTimeUtc", "endTimeUtc", "failureReason")}
                            for r in runs]
    if runs:
        now = datetime.now(timezone.utc)
        body = {"filters": [], "orderBy": [{"orderBy": "ActivityRunStart", "order": "ASC"}],
                "lastUpdatedAfter": (now - timedelta(days=2)).isoformat(), "lastUpdatedBefore": now.isoformat()}
        acts = requests.post(f"{API}/workspaces/{ws}/datapipelines/pipelineruns/{runs[0]['id']}/queryactivityruns",
                             headers=h, json=body, timeout=60)
        rows = acts.json().get("value", []) if acts.ok else []
        out["latest_run_activities"] = [
            {"activity": r.get("activityName"), "type": r.get("activityType"), "status": r.get("status"),
             "start": r.get("activityRunStart"), "end": r.get("activityRunEnd"), "duration_ms": r.get("durationInMs"),
             "rows_copied": (r.get("output") or {}).get("rowsCopied"),
             "error": ((r.get("error") or {}).get("message") or "")[:300]} for r in rows]
        if not acts.ok:
            out["activity_query_error"] = f"{acts.status_code}: {acts.text[:300]}"

    tables = requests.get(f"{API}/workspaces/{ws}/lakehouses/{lh}/tables", headers=h, timeout=60)
    out["lakehouse_tables"] = ([t["name"] for t in tables.json().get("data", [])] if tables.ok
                               else f"{tables.status_code}: {tables.text[:300]}")
    text = json.dumps(out, indent=2)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
