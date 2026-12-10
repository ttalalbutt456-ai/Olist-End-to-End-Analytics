# Power BI

| Path | What it is |
|---|---|
| `OlistAnalytics/OlistAnalytics.pbip` | **Main deliverable** - Power BI Project (open in Power BI Desktop). Optimized semantic model (TMDL, Import from the Gold Parquet snapshot) + the 3-page report (PBIR). |
| `optimization/OlistAnalytics_Baseline/` | The first-draft ("before") model with the same report, kept for the before/after comparison. |
| `optimization/queries/*.dax` | 8 benchmark queries that reproduce the report visuals' queries. |
| `optimization/measurements/` | Raw engine measurements (DMV dumps, timings, DAX Studio `.vpax` exports, Tabular Editor BPA output) for both models; the final comparison is `baseline/` vs `optimized/` (one session, 2026-12-09), earlier sessions are kept in the dated folders. |
| `optimization/bpa/` | Microsoft's standard Best Practice Analyzer rules (`BPARules.json`, MIT, source in `SOURCE.txt`) and the documented exceptions (`bpa_exceptions.csv`). |
| `tools/model_spec.py` | Single source of truth: relationships, column policy, 48 shared DAX measures plus 1 optimized-only measure, with definitions and descriptions, RLS roles. |
| `tools/build_semantic_model.py` | Writes the TMDL semantic model (`--profile baseline|optimized`, `--mode import|directlake`). |
| `tools/build_report.py` | Writes the PBIR report (3 pages) bound to the model. |
| `tools/PbiProbe/` | Small .NET 8 tool (Microsoft TOM + ADOMD.NET) that talks to Power BI Desktop's local engine: refresh, VertiPaq DMVs, cold/warm query timings, RLS test queries, TMDL validation, measure evaluation. |
| `tools/run_rls_tests.py` | Runs the RLS test queries for every static role and every demo user of the dynamic role through PbiProbe; writes `reports/optimization/rls_test_results_<label>.csv`. |
| `tools/summarize_measurements.py` | Turns the raw PbiProbe measurements, the `.vpax` files, the BPA results and the Performance Analyzer exports of both models into the before/after tables in `reports/optimization/`. |
| `tools/run_bpa.py` | Runs Tabular Editor 2's Best Practice Analyzer (command line) on the baseline, optimized and Direct Lake TMDL models; writes `reports/optimization/bpa_*.csv`. Needs `TabularEditor.exe` (free, github.com/TabularEditor/TabularEditor releases). |
| `tools/validate_pbir.py` | Validates every PBIR JSON file against Microsoft's published JSON schemas. |
| `tools/document_model.py` | Writes `documentation/powerbi_model.md` from the model spec, the report definition and the RLS results. |
| `../fabric/semantic_model/` | Direct Lake variant of the optimized model for the Fabric lakehouse (deployed by `fabric/deploy/deploy_fabric.py`). |

## Re-generate and open

```powershell
.venv\Scripts\python.exe powerbi\tools\build_semantic_model.py --profile optimized --out powerbi\OlistAnalytics
.venv\Scripts\python.exe powerbi\tools\build_report.py --out powerbi\OlistAnalytics
start powerbi\OlistAnalytics\OlistAnalytics.pbip
```

The model reads `data/gold/powerbi/*.parquet` through the M parameter `GoldFolder` (absolute path written at
generation time; change it under *Transform data → Edit parameters* if the project is moved).  After opening, click
**Refresh** once (a PBIP does not store data).

## Testing RLS in Desktop

*Modeling → View as* → tick a role, e.g. `Region - South`, or tick **Other user** =
`manager.south@olist-demo.example` together with the role `Regional Manager (dynamic)`.  The same checks are scripted
(`PbiProbe query <port> -q "<DAX>" --role "Region - South"`) and their results are in `reports/optimization/`.
