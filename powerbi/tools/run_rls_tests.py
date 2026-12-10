"""Row-level-security tests against the Power BI Desktop local engine (via PbiProbe).

For every static role and every demo user of the dynamic role, the same DAX query (revenue / orders / customers by
customer region) is run under that security context, and the visible regions and totals are compared with the
unrestricted result.  Output: reports/optimization/rls_test_results_<label>.csv.

Static roles are tested with real engine enforcement (connection property Roles=...).  For the dynamic role the
Desktop local engine cannot impersonate a non-Windows user (EffectiveUserName fails with a Windows S4U error), so the
role's own filter expression is read from the model and evaluated with USERPRINCIPALNAME() replaced by each test UPN.
That verifies the role logic and the mapping table; enforcement for real users must be confirmed in the Power BI
service ("Test as role") after publishing.

    python powerbi/tools/run_rls_tests.py --port <engine port> --probe <PbiProbe.exe>
"""
from __future__ import annotations

import argparse
import io
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "optimization"
DAX = ('EVALUATE SUMMARIZECOLUMNS(dim_customer[customer_region], "rev", [Total Revenue], '
       '"orders", [Total Orders], "customers", [Total Customers]) ORDER BY dim_customer[customer_region]')
STATIC = {"Region - North": "North", "Region - Northeast": "Northeast", "Region - Central-West": "Central-West",
          "Region - Southeast": "Southeast", "Region - South": "South"}
DYNAMIC_ROLE = "Regional Manager (dynamic)"
USERS = {"manager.north@olist-demo.example": "North", "manager.northeast@olist-demo.example": "Northeast",
         "manager.centralwest@olist-demo.example": "Central-West", "manager.southeast@olist-demo.example": "Southeast",
         "manager.south@olist-demo.example": "South", "director.national@olist-demo.example": "ALL",
         "unknown.person@olist-demo.example": "NONE"}


def run(probe: str, port: str, role: str | None = None, user: str | None = None) -> pd.DataFrame:
    cmd = [probe, "query", port, "-q", DAX]
    if role:
        cmd += ["--role", role]
    if user:
        cmd += ["--user", user]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[:1500])
    df = pd.read_csv(io.StringIO(r.stdout), sep="\t")
    df.columns = ["region", "revenue", "orders", "customers"]
    return df.dropna(subset=["revenue"])


def run_dax(probe: str, port: str, dax: str) -> pd.DataFrame:
    r = subprocess.run([probe, "query", port, "-q", dax], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[:1500])
    df = pd.read_csv(io.StringIO(r.stdout), sep="\t")
    df.columns = ["region", "revenue", "orders", "customers"]
    return df.dropna(subset=["revenue"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--probe", required=True)
    ap.add_argument("--label", default="optimized")
    a = ap.parse_args()
    full = run(a.probe, a.port).set_index("region")
    rows = []

    def check(context: str, expected: str, df: pd.DataFrame):
        visible = sorted(df["region"].tolist())
        if expected == "ALL":
            exp_regions = sorted(full.index.tolist())
        elif expected == "NONE":
            exp_regions = []
        else:
            exp_regions = [expected]
        rev = round(float(df["revenue"].sum()), 2)
        exp_rev = round(float(full.loc[exp_regions, "revenue"].sum()), 2) if exp_regions else 0.0
        ok = visible == exp_regions and abs(rev - exp_rev) < 0.01
        rows.append({"model": a.label, "security_context": context, "expected_regions": ",".join(exp_regions) or "(none)",
                     "visible_regions": ",".join(visible) or "(none)", "visible_revenue": rev,
                     "expected_revenue": exp_rev, "visible_orders": int(df["orders"].sum()) if len(df) else 0,
                     "result": "PASS" if ok else "FAIL"})

    check("no role (model author)", "ALL", full.reset_index())
    for role, region in STATIC.items():
        check(f"role: {role}", region, run(a.probe, a.port, role=role))
    try:  # engine impersonation - expected to fail on the Desktop engine for non-Windows identities
        run(a.probe, a.port, role=DYNAMIC_ROLE, user=next(iter(USERS)))
        impersonation = "worked"
    except RuntimeError as exc:
        first = next((ln for ln in str(exc).splitlines() if "Exception:" in ln), str(exc).splitlines()[0])
        impersonation = "not available on the Desktop local engine: " + first.split("Exception:", 1)[-1].strip()[:200]
    info = subprocess.run([a.probe, "info", a.port], capture_output=True, text=True, timeout=120).stdout
    expr = next(line.split("\t", 3)[3] for line in info.splitlines()
                if line.startswith(f"role\t{DYNAMIC_ROLE}\tdim_customer\t"))
    for user, region in USERS.items():
        pred = expr.replace("USERPRINCIPALNAME ()", f'"{user}"').replace("USERPRINCIPALNAME()", f'"{user}"')
        assert user in pred, "USERPRINCIPALNAME() not found in the role expression"
        dax = (f"EVALUATE CALCULATETABLE(SUMMARIZECOLUMNS(dim_customer[customer_region], \"rev\", [Total Revenue], "
               f"\"orders\", [Total Orders], \"customers\", [Total Customers]), FILTER(ALL(dim_customer), {pred})) "
               f"ORDER BY dim_customer[customer_region]")
        check(f"dynamic role expression with USERPRINCIPALNAME() = {user}", region, run_dax(a.probe, a.port, dax))
    print("Dynamic-role engine impersonation:", impersonation)
    res = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    res.to_csv(OUT / f"rls_test_results_{a.label}.csv", index=False)
    print(res.to_string(index=False))
    print(f"{(res['result'] == 'PASS').sum()}/{len(res)} RLS checks passed")
    return 0 if (res["result"] == "PASS").all() else 1


if __name__ == "__main__":
    raise SystemExit(main())
