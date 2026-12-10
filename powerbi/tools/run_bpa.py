"""Run Tabular Editor 2's Best Practice Analyzer (command line) on the TMDL models and tabulate the findings.

Rules: Microsoft's standard rule set (`powerbi/optimization/bpa/BPARules.json`, a copy of
github.com/microsoft/Analysis-Services/BestPracticeRules/BPARules.json - MIT licence; source commit recorded in
`powerbi/optimization/bpa/SOURCE.txt`).

    python powerbi/tools/run_bpa.py --te "D:\\olist-analytics-ext\\tools\\TabularEditor2\\TabularEditor.exe" --stage before
    python powerbi/tools/run_bpa.py --te <TabularEditor.exe> --stage after

Outputs per model and stage: raw console output in `powerbi/optimization/measurements/<model>/bpa_<stage>.txt`, parsed
findings in `reports/optimization/bpa_<model>_<stage>.csv`, and the rule-by-rule comparison in
`reports/optimization/bpa_comparison.csv`.  Tabular Editor exits with code 1 when any rule is violated; that is
expected and not treated as a failure of this script.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "powerbi/optimization/bpa/BPARules.json"
MODELS = {
    "baseline": ROOT / "powerbi/optimization/OlistAnalytics_Baseline/OlistAnalytics.SemanticModel/definition",
    "optimized": ROOT / "powerbi/OlistAnalytics/OlistAnalytics.SemanticModel/definition",
    "directlake": ROOT / "fabric/semantic_model/OlistAnalytics.SemanticModel/definition",
}
LINE = re.compile(r'^(?P<object>.+?) violates rule "\[(?P<category>[^\]]+)\] (?P<rule>.+)"\s*$')


def run(te: Path, model_dir: Path) -> str:
    p = subprocess.run([str(te), str(model_dir), "-A", str(RULES)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=600)
    if "Running Best Practice Analyzer" not in p.stdout:
        raise RuntimeError(f"Tabular Editor did not run BPA on {model_dir}:\n{p.stdout}\n{p.stderr}")
    return p.stdout


def parse(text: str) -> pd.DataFrame:
    rows = [m.groupdict() for m in map(LINE.match, text.splitlines()) if m]
    df = pd.DataFrame(rows, columns=["object", "category", "rule"])
    severity = {f"[{r['Category']}] {r['Name']}" if not r["Name"].startswith("[") else r["Name"]: r.get("Severity")
                for r in json.loads(RULES.read_text(encoding="utf-8-sig"))}
    df["severity"] = [severity.get(f"[{c}] {r}") for c, r in zip(df["category"], df["rule"])]
    return df


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--te", type=Path, required=True, help="path to TabularEditor.exe (Tabular Editor 2)")
    ap.add_argument("--stage", choices=["before", "after"], required=True,
                    help="before = models as first submitted; after = after fixing the BPA findings")
    ap.add_argument("--models", nargs="*", default=list(MODELS))
    a = ap.parse_args()
    out = ROOT / "reports/optimization"
    for name in a.models:
        text = run(a.te, MODELS[name])
        raw = ROOT / "powerbi/optimization/measurements" / name / f"bpa_{a.stage}.txt"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(text, encoding="utf-8")
        df = parse(text)
        df.to_csv(out / f"bpa_{name}_{a.stage}.csv", index=False)
        print(f"{name:10s} {a.stage:6s}: {len(df):4d} findings, {df['rule'].nunique():2d} rules")
    # rule-by-rule comparison of every stage/model file that exists
    frames = []
    for f in sorted(out.glob("bpa_*_*.csv")):
        m = re.match(r"bpa_(?P<model>[a-z]+)_(?P<stage>before|after)\.csv", f.name)
        if m:
            d = pd.read_csv(f)
            frames.append(d.assign(column=f"{m['model']}_{m['stage']}"))
    if frames:
        allf = pd.concat(frames)
        comp = (allf.groupby(["category", "rule", "severity", "column"], dropna=False).size().unstack("column", fill_value=0)
                .reset_index())
        order = [c for s in ("before", "after") for c in (f"baseline_{s}", f"optimized_{s}", f"directlake_{s}") if c in comp]
        comp = comp[["category", "rule", "severity"] + order].sort_values(order[0] if order else "rule", ascending=False)
        comp.to_csv(out / "bpa_comparison.csv", index=False)
        print(comp.to_string(index=False))


if __name__ == "__main__":
    main()
