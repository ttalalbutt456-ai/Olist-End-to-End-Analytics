# AI usage log

**Honest summary.**  This project was built by an AI coding agent - **Claude Code (model Claude Opus 5.5, Anthropic)
running in the Claude desktop app** - acting on a single detailed instruction written by the student (the "master
execution prompt", which asked the agent to implement, run, test and document the whole assignment).  The agent wrote
the code, ran it on the student's computer, read the outputs and wrote the documents.  The student did **not**
hand-write the code or the analysis.  The agent also operated Power BI Desktop, DAX Studio and Tabular Editor on the
student's laptop through desktop automation (screenshots, Performance Analyzer, BPA, VertiPaq exports); those captures
are the agent's, not the student's.  Steps that needed the student (approving tool downloads, signing in to Azure /
Fabric, choosing the Fabric capacity) were done by the student and are marked as such; what is still open is in
`outstanding_issues.md`.

The grading brief asks for an AI-use log; this file is that log.  The "Human verification" column records what the
student has to check before submission; it is **not** pre-filled as done.

| # | Area | Tool | What the AI did | How the output was verified (by the AI, automatically) | Human verification still required (student) |
|---|---|---|---|---|---|
| 1 | Requirements | Claude Code | Read the assignment .docx, built `requirements_matrix.csv`, `environment_audit.md`, `initial_project_plan.md` | Every row traced to a section of the brief | Check the matrix against the brief |
| 2 | Data acquisition | Claude Code | Downloaded the dataset from Kaggle's public endpoint, wrote `download_data.py` with SHA-256 checks | Zip integrity test, checksums, row counts | - |
| 3 | Ingestion (Bronze) | Claude Code | Wrote `src/olist/ingestion.py`, Fabric pipeline JSON, audit notebook | Bronze row counts reconciled with an independent CSV count; unit tests; the same audit in Fabric | Check the pipeline run history in the Fabric portal |
| 4 | Profiling, cleaning, GX | Claude Code | Wrote profiling, Silver cleaning rules, Great Expectations suites | GX checkpoint results, unit tests | Review the cleaning rules (`notebooks/03`) and the DQ report |
| 5 | Gold star schema | Claude Code | Designed grains, keys, unknown members; wrote `gold.py` + PySpark mirror | Grain/RI/row-count tests, GX gold suites | Be able to explain grain and keys in the viva |
| 6 | EDA + statistics | Claude Code | Chose the tests, wrote `eda.py`, `stats_analysis.py`, interpreted results | Results recomputed from data; assumption checks in code | Re-read the interpretation and caveats |
| 7 | ML (Track 5) | Claude Code | Problem framing, point-in-time features, leakage audit, baselines, LightGBM, PyTorch MLP, SHAP, MLflow | Chronological split, leakage tests, SHAP additivity check, MLflow run listing | Open the MLflow UI; understand the leakage audit |
| 8 | Power BI | Claude Code | Generated TMDL model (measures, RLS) and PBIR report by script; measured models with a TOM/ADOMD tool | Engine refresh, DMV sizes, timed queries, RLS queries (see optimisation report) | Open the PBIP in Power BI Desktop and re-run Performance Analyzer once yourself |
| 9 | Fabric deployment | Claude Code | Wrote `fabric/deploy/deploy_fabric.py` (REST API), five Fabric notebooks, the pipeline JSON and the Direct Lake model; after the student signed in (`az login`) and chose the trial capacity, ran the deployment, the pipeline, the ML notebook and the model check through the REST APIs, and wrote `fabric_status.py` and `fabric_reconcile.py` to read the results back | Pipeline and activity status from the Fabric API; every Fabric Silver/Gold table compared with the local table; Direct Lake measure values compared with Power BI Desktop; GX and model results downloaded from OneLake and compared (`fabric_deployment.md`) | Open the workspace in the Fabric portal, check the report pages and *Test as role*, take screenshots |
| 10 | Documents | Claude Code | Wrote generators for the memo, appendix, project documentation, README, viva bank, QA report, outstanding issues, progress tracker and demo instructions (`documentation/build_documents.py` + `documentation/templates/`), and for the deck and script (`presentation/build_deck.py`); every number is read from a result file at build time | Memo PDF = 1 page and appendix PDF = 2 pages counted automatically on the PDFs; every deck slide rendered through PowerPoint and inspected as an image | Read everything; open the two .docx files in Word and confirm the page counts; rehearse; adjust wording to your own voice |
| 11 | Final audit | Claude Code | Updated the requirements matrix with execution and test status, re-ran the full test suite, exported the MLflow run listing, initialised a local git repository and checked tracked files for secrets | `pytest -v` log kept; matrix statuses traced to evidence files | Check the matrix and QA report; decide on the blocked items (`outstanding_issues.md`) |
| 12 | Power BI tool evidence | Claude Code (desktop automation) | After the student approved the downloads: installed Tabular Editor 2.29.0 and DAX Studio 3.6.2 (portable, official GitHub releases) on D:; ran the Best Practice Analyzer (CLI) before and after fixing its findings in the generator; re-measured both models back to back in one session; exported VertiPaq Analyzer files with DAX Studio; recorded and exported Performance Analyzer for both models; captured the three report pages | BPA output parsed into `reports/optimization/bpa_*.csv`; VPAX sizes compared with the DMV sizes (within 0.01%); Performance Analyzer JSON parsed and matched to the on-screen values; 49/49 measures and 13/13 RLS checks re-run | Look at the screenshots and the BPA exceptions; try DAX Studio Server Timings yourself (it would not start in the automated session) |

## Rules the agent followed

* No number in any document was typed by hand: every figure comes from a file in `reports/`, `artifacts/` or
  `evidence/` produced by code in this repository.
* Nothing was marked as passed without being executed.  Items that could not run are reported as open, not
  simulated (for example the DAX Studio Server Timings trace).
* Screenshots were cropped so that they do not show the signed-in account name.
* No credentials were requested from or stored for any service; no paid service was enabled.

## Log of significant AI decisions and corrections

| When | Decision / issue | Outcome |
|---|---|---|
| Phase 0 | Pinned pandas 2.1.4 because Great Expectations 1.3.5 needs pandas < 2.2 (first install failed) | Install resolved |
| Phase 0 | Chose late-delivery prediction (feasible without leakage at approval time) | Documented in `initial_project_plan.md` |
| Phase 1 | Timestamps with second resolution could tie between batches in "latest batch wins" | Switched to microsecond timestamps + stable sort |
| Phase 5 | Added `shipping_limit_date` and label-maturity caveats to the leakage audit after code review | `features.LEAKAGE_AUDIT` |
| Phase 5 | The first protocol tuned on one validation quarter that turned out to be the most disrupted period (late rate 12.9%); switched to rolling-origin CV over three quarters. The test period had already been scored in the two earlier attempts | Earlier MLflow runs kept and tagged `stage1_superseded...` / `stage2_superseded...`; disclosed in `ml_documentation.md`, deck and viva bank |
| Phase 5 | Decision tree missed the 0.6 ROC-AUC sanity bar on test (0.589) | Kept as a strict xfail test with the reason, not hidden; first failing log kept |
| Phase 8 | Word's own PDF export hung (both page statistics and Save as PDF); cause most likely the disconnected default USB printer. Only the agent's own Word processes were stopped; the student's open Word window and the default printer were left untouched | PDFs printed from an HTML twin with headless Microsoft Edge; page limits checked on those PDFs |
| Phase 8 | Slide titles wrapped and overlapped subtitles; delivered-order count on one slide (96,476) disagreed with the KPI (96,470) | Title font sized to length; count filtered to delivered orders with a delivery date |
| Phase 8 | Speaker notes ran about 14.5 minutes | Rewritten to about 11.3 minutes |
| Phase 8 | Review found causal wording ("main driver", "drives") for an observational association | Reworded to association language in the deck, memo, viva bank and ML documentation |
| Phase 9 | A literal line break inside a Python string broke `build_documents.py` after an edit | Found when the script failed to parse; fixed and re-run |
| Phase 9 | Deck renamed to the brief's suggested `presentation/executive_presentation.pptx` | Rebuilt; old file removed |
| Phase 10 | Tabular Editor's real BPA found 76 findings on the submitted model, including issues the interim 11-rule check had missed (column descriptions, number formats, unqualified column references in the RLS filters, an unsorted month column, a never-activated relationship, two unused columns) | Fixed in `model_spec.py` / `build_semantic_model.py`; 18 findings left, each justified in `powerbi/optimization/bpa/bpa_exceptions.csv` |
| Phase 10 | Timings on 2026-12-08 were 2-3x slower than on 2026-12-07 (busy laptop), so comparing the new optimized numbers with the old baseline numbers would not have been fair | Both models re-measured back to back on 2026-12-09; earlier sessions archived in dated folders |
| Phase 10 | The optimisation report's size table mixed decimal megabytes (column parts) and MiB (total) | All sizes now in MiB, as in VertiPaq Analyzer |
| Phase 10 | Re-measured with 4 repeat refreshes per model, the earlier "16% faster refresh" (2 runs per model) did not hold | Reported as no improvement |
| Phase 10 | In the baseline's Performance Analyzer export the seller visual appears twice: a query still running when recording started (cancelled) and the measured one | Cancelled entries (status 3) excluded from the summary; values match the screen |
| Phase 10 | DAX Studio's Server Timings button did not start a trace (no error in its log) | Not simulated; listed in `outstanding_issues.md` |
| Phase 11 (Fabric) | The Claude in Chrome extension was not connected, so the Fabric portal could not be used; the Azure CLI was used instead. The student completed `az login` and chose the capacity (their own trial, not a paid or someone else's capacity) | Deployment and runs through the REST APIs; no portal screenshots |
| Phase 11 (Fabric) | Report creation failed: the service needs the full `byConnection` object in `definition.pbir` | Deploy script fixed; first failed log kept (`evidence/fabric/deploy_run1.log`) |
| Phase 11 (Fabric) | Pipeline attempt 1 failed at the GX notebook: `%pip` is disabled in pipeline runs. Attempt 2 enabled it with `_inlineInstallationEnabled`, but the package was then still not importable | Both notebooks now install with a pip subprocess that raises on failure; both failed runs kept (`fabric_status_attempt1_failed.json`, `fabric_status_attempt2_failed.json`) |
| Phase 11 (Fabric) | Direct Lake refresh failed (`cannot access the source Delta table 'dim_date'`): it ran before the SQL endpoint had picked up the new Gold tables | The script syncs the SQL endpoint first; `schemaName: dbo` added to every Direct Lake partition; BPA re-run (unchanged); failed result kept |
| Phase 11 (Fabric) | The laptop slept for about a day during attempt 2; the deploy script's token expired and its wall-clock timeout fired although the pipeline had finished | Job polling now counts polls, renews the token on HTTP 401 and prints HTTP errors; the app was asked to keep the computer awake during runs |
| Phase 11 (Fabric) | Fabric's Delta tables use deletion vectors, which the plain delta-rs reader rejects | `fabric_reconcile.py` reads through delta-rs' DataFusion engine; reads retried after a transient network error |
| Phase 11 (Fabric) | Pipeline attempt 3 failed: there is no build of Great Expectations 1.3.5 (the local pin) for Fabric's Python 3.13 | The notebooks install the local pin when a wheel exists, otherwise the nearest compatible release, and record the version used (`evidence/fabric/fabric_versions_*.json`); the GX results are compared with the local ones, not assumed equal |
| Phase 11 (Fabric) | ML notebook run 1 failed with only a generic cancellation reason; run 2 showed (through a step log written to the lakehouse) that the runtime's preinstalled SHAP cannot be imported with its NumPy 2 | The notebook writes each step and any traceback to `Files/evidence/fabric_nb05_progress.log`, installs pinned or nearest-compatible wheels instead of trusting preinstalled packages, and turns off Fabric's default MLflow autologging (the package logs its runs explicitly); failed runs kept (`ml_run_attempt1_failed.json`, `ml_attempt2_failed_*.log`) |
| Phase 11 (Fabric) | The first reconciliation compared only row counts, totals and flag counts and reported every check equal. A value-by-value comparison, added after the Fabric ML scores differed from the local ones, found four PySpark Silver/Gold rules that did not behave like their pandas versions (approximate median, accent stripping, null flag, rounding of ties) | Rules fixed in `nb_02`/`nb_03`; the reconciliation now compares every value; pipeline and ML notebook re-run; first results kept in `evidence/fabric/before_silver_fix/` |
| Phase 11 (Fabric) | The ML dataset still differed after that fix. A local test showed the feature code itself depends on the input row order (tie-breaks), which the earlier local runs could not reveal because the tables were always read in the same order | First documented and left open; on the student's decision ("Fix and re-train") the tie-breaks were replaced by explicit rules, `tests/test_feature_row_order.py` now passes, the models were re-trained with the same protocol and search space (MLflow `stage4_final_order_invariant_features`; the stage-3 runs are kept, tagged superseded) and the Fabric ML notebook re-run: Fabric now builds an identical dataset |
