# Requirements compliance audit

**Date:** 2026-12-10 &nbsp;|&nbsp; **Reference:** `Assignment-3-4-IDS-06102026-083345am.docx` (the assignment brief) &nbsp;|&nbsp; **Matrix:** `documentation/compliance_audit_matrix.csv` (62 requirements, one row each, with expected vs actual implementation, location, verification, evidence, status and corrective action)

The audit was carried out by the AI agent and changed nothing in the project. The only files written are this report and the matrix.

> **Updated after the correction phase (2026-12-10).** R52 (presenter name) moved from FAIL to PASS, and R55 (GitHub repository) from BLOCKED to PASS once the project was pushed and the upload checked. The memo, deck and appendix now name both models the same way. No other status changed: the remaining PARTIAL and BLOCKED items need the student, a live event or the instructor. Each change is recorded in the matrix column `change_in_correction_phase`. Procedures for the manual items: `documentation/manual_evidence_procedures.md`. Initial audit: 53 of 62 PASS (85.5%), 81.5 points verified.

## How the audit was done

Every requirement in the brief was listed: the 7 core stages, the Track 5 scope, the 5 deliverables, the slide flow, the overview items (late data drop, personalised scope, process evidence, viva) and the rubric components. Each requirement was then checked against the project itself, not against the project's own documentation.

**Executed in this audit**

- **Test suite:** 72 passed, 1 xfailed (the documented decision-tree ROC-AUC < 0.6).
- **Data:** row counts of all 9 raw CSVs and every Bronze, Silver and Gold Delta table.
- **Notebooks:** the saved outputs of all 13 notebooks: execution order, error outputs and warnings.
- **Statistics:** the headline results recomputed from Gold. n, means, Mann-Whitney U, Cliff's delta and the regional late-rate ratio all match the reported values exactly.
- **ML:** every model's test PR-AUC and ROC-AUC recomputed from the saved predictions. All 5 match `model_comparison.csv` exactly.
- **Power BI project:** the files parsed directly: tables, relationships, 49 measures, 6 roles, 3 report pages.
- **Optimisation files:** both VPAX files opened; the raw Tabular Editor output, the BPA comparison and the query benchmark read.
- **Screenshots:** every image in the project listed, and the optimisation screenshots viewed.
- **Live Fabric workspace** (read-only REST): 12 items, job history of the pipeline and the 5 notebooks, 29 lakehouse tables, and the capacity, which is the student's trial.
- **Dependencies:** all 21 pins in `requirements.txt` compared with the installed packages. All match.
- **Deliverables:** page counts of the memo and appendix PDFs; all 14 slides, their notes and visuals read; placeholders searched; git and GitHub state checked.

**Not re-run, with the reason**

- **Notebooks:** re-executing would overwrite their saved outputs. Results were recomputed independently instead.
- **Pipeline:** `run_pipeline.py` would rewrite the data layers.
- **Fabric reconciliation:** its result from 2026-12-09 was inspected instead.
- **Power BI Desktop measurements:** these need the GUI.

**Statuses:** PASS = implemented and verified by execution or by evidence; PARTIAL = implemented but incomplete or not fully verified; FAIL = missing or wrong; BLOCKED = needs external access, authentication, a live event or unavailable data.

## 1. Overall compliance

| Status | Requirements |
|---|---|
| PASS | 55 |
| PARTIAL | 3 |
| FAIL | 0 |
| BLOCKED | 4 |
| **Total** | **62** |

**Compliance: 55 of 62 requirements pass (88.7%)** (initial audit: 53, 85.5%). No requirement that can be checked from the files is missing outright. All 4 BLOCKED items depend on a live event or the instructor.

## 2. Marks coverage against the rubric (100 points)

Each rubric component's weight is multiplied by the share of its requirements that PASS. **This measures how much of each component is backed by verified evidence. It is not a predicted grade:** the instructor judges quality, and 25 points depend on live performance, which no file can show.

| Component | Weight | Reqs | PASS | PARTIAL | FAIL | BLOCKED | Verified coverage | Not verified |
|---|---|---|---|---|---|---|---|---|
| Pipeline and data modelling (Fabric + Python) | 20 | 14 | 14 | 0 | 0 | 0 | 20.0 | 0.0 |
| Analysis and statistical rigor | 15 | 3 | 3 | 0 | 0 | 0 | 15.0 | 0.0 |
| Power BI model, report, and optimization evidence | 15 | 19 | 16 | 3 | 0 | 0 | 12.6 | 2.4 |
| Specialization track | 20 | 10 | 10 | 0 | 0 | 0 | 20.0 | 0.0 |
| Executive presentation and storytelling | 15 | 7 | 6 | 0 | 0 | 1 | 12.9 | 2.1 |
| Live viva / Q&A | 10 | 1 | 0 | 0 | 0 | 1 | 0.0 | 10.0 |
| Process evidence, documentation, AI log | 5 | 8 | 6 | 0 | 0 | 2 | 3.8 | 1.2 |
| **Total** | **100** | **62** | **55** | **3** | **0** | **4** | **84.2** | **15.8** |

Rows are rounded to one decimal, so they may not add up exactly to the total.

- **Verified:** 84.2 points have evidence checked in this audit (81.5 in the initial audit).
- **Not verified:** 15.8 points. Of these:
  - 10.0 is the viva and about 2.1 is the in-person presentation. Both happen live.
  - 2.4 is optimisation evidence that needs the student's own screenshots.
  - 1.2 is the late data drop and the personalised scope.
- **Unverified estimate:** if the student completes the corrective actions below, every file-checkable requirement would pass. The live 12.1 points would still depend on the presentation and the viva.

## 3. Missing, failed and incomplete requirements

| ID | Requirement | Status | What is missing |
|---|---|---|---|
| R21 | Row-level security by region | PARTIAL | The dynamic role was tested only by evaluating its filter expression, never through *View as* (Desktop) or *Test as role* (Fabric). The 5 static roles passed with real engine enforcement |
| R31 | DAX Studio | PARTIAL | Only the optimised model's q06 run was captured. No baseline run, no Server Timings (storage vs formula engine) |
| R32 | Screenshots of the student's own model metrics | PARTIAL | No screenshot of model size (VertiPaq Analyzer) or of the BPA results. The 3 optimisation screenshots that exist were taken by the AI agent |
| R61 | Late data drop processed | BLOCKED | The instructor's drop has not been received; the mechanism is ready and tested (R60) |
| R62 | Personalised scope (W1 "seed assignment") | BLOCKED | No instructor-assigned scope found in the brief or the project |
| R53 | Presented in person (~12 min + Q&A) | BLOCKED | Live event; the script estimates 12.2 min |
| R54 | Live viva | BLOCKED | Live event; `viva_preparation.md` exists |

### Where Fabric is used and where local work stands in

Ingestion, Silver, Gold, Great Expectations, Direct Lake and MLflow all run in Fabric (R02-R04, R07, R11, R22, R45). Three things are local, and should be named as local if asked:

- The **report screenshots and all optimisation measurements** come from the local Power BI Desktop model in Import mode. The Direct Lake model in Fabric was checked only by a refresh and 5 measure values, plus a BPA run of its definition.
- The **Fabric-hosted report** ("Olist Analytics Report") exists but has not been opened in the portal. Its rendering is unverified.
- The **Fabric MLflow experiment** was confirmed through the REST API and the files it wrote, not in the portal UI.

## 4. Critical issues that could cost marks

1. **Optimisation evidence is not the student's own screenshots** (Power BI component, 15 points). The brief says these screenshots are things "an AI cannot produce for them". The numbers are real tool output, but:
   - there is no model-size screenshot and no BPA screenshot;
   - the existing screenshots were captured by the AI agent, as `ai_usage_log.md` says openly.

   This is the most likely point of challenge.
2. **Resolved 2026-12-10:** the project is in the private repository `https://github.com/ttalalbutt456-ai/Olist-End-to-End-Analytics`. Both commits are credited to Talal Saleem Butt, and GitHub's commit and file tree equal the local ones. **Still to do:** a private repository is visible only to the people added to it, so give the instructor access before submitting. *Original finding:* ~~The GitHub repo is a named deliverable and is not pushed yet.~~
3. ~~Placeholder name on the title slide and the memo.~~ **Resolved 2026-12-10:** Talal Saleem Butt on slide 1, in the memo and in the file metadata.
4. **Resolved 2026-12-10:** the memo, slides 2 and 12, the README and the viva notes now name both models (LightGBM, chosen in advance by cross-validation: 23% / 0.69; logistic regression, best on test: 25% / 0.74), consistent with slide 11 and the appendix. *Original finding:* ~~The memo quotes the best test result without naming the model.~~ Section 2 says the riskiest 10% held 25% of late orders, with ROC-AUC 0.74. Those are logistic regression's numbers. The model chosen in advance by cross-validation is LightGBM: 23.2% and 0.687.

   The appendix explains this correctly, but the memo alone can be read as picking the best test score. Name the model, or quote both.
5. **The dynamic RLS role is untested in any interface.** It is a likely viva demo request: "show me what the South manager sees".
6. **25 points are live (presentation and viva), and most of the work was done by an AI agent.** The student must be able to explain:
   - every number in the deck;
   - the four attempts at the test period;
   - why LightGBM was selected even though logistic regression scored higher on the test;
   - the 2 failed GX expectations;
   - the two queries that got slower (q04, q08).
7. **Late data drop.** If the instructor released a drop in weeks 6-7 and it was missed, that work is absent. Confirm with the instructor.
8. **Personalised scope.** If the instructor assigned a personal question or seed in week 1, the project's self-chosen question may not match it. Confirm.

## 5. Prioritised correction plan

| # | Action | Fixes | Who | Effort |
|---|---|---|---|---|
| 1 | ~~Commit the corrections, create a private repo and push~~ **Done 2026-12-10.** Still open: add the instructor as a collaborator | R55 | Student | 2 min |
| 2 | ~~Put the real name in both build scripts and re-run them~~ **Done 2026-12-10** | R52 | Agent | - |
| 3 | ~~Name the model behind the memo's top-10% and ROC-AUC figures; rebuild~~ **Done 2026-12-10** | Issue 4 | Agent | - |
| 4 | Take your own optimisation screenshots: VertiPaq Analyzer for both models, Tabular Editor BPA before/after, Performance Analyzer before/after, DAX Studio Server Timings for q06 on both models. Save them to `evidence/optimization/` and add them to deck slide 10 | R31, R32 | Student | 45-60 min |
| 5 | Test the dynamic role with *View as* in Desktop and *Test as role* in Fabric; screenshot both | R21 | Student | 15 min |
| 6 | Open the Fabric workspace: check the report's 3 pages render, the pipeline run history and the MLflow experiment; take cropped screenshots (no account name) | Fabric notes, R45 | Student | 15 min |
| 7 | Ask the instructor about the late data drop and the personalised scope | R61, R62 | Student | - |
| 8 | Rehearse with `presentation_script.md` and `viva_preparation.md`; run the demo once | R53, R54 | Student | 2-3 h |

## 6. Commands for what could not be verified here

Run from the project folder in PowerShell.

**GitHub (R55):** pushed 2026-12-10 to `https://github.com/ttalalbutt456-ai/Olist-End-to-End-Analytics` (private). To give the instructor access, replace `<username>` with their GitHub username:

```powershell
gh api -X PUT repos/ttalalbutt456-ai/Olist-End-to-End-Analytics/collaborators/<username> -f permission=pull
```

**Re-run the tests and the notebooks.** The notebook build re-executes all 13 notebooks and overwrites their saved outputs:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

```powershell
.venv\Scripts\python.exe notebooks\build_notebooks.py
```

**Fabric live checks** (read-only; needs `az login`):

```powershell
.venv\Scripts\python.exe fabric\deploy\fabric_status.py
```

```powershell
.venv\Scripts\python.exe fabric\deploy\fabric_reconcile.py --out evidence\fabric\fabric_vs_local_reconciliation.csv
```

**BPA re-run** (portable Tabular Editor 2 copy used for the project):

```powershell
.venv\Scripts\python.exe powerbi\tools\run_bpa.py --te "D:\olist-analytics-ext\tools\TabularEditor2\TabularEditor.exe" --stage after
```

**Rebuild the deck and documents** after the name or memo change:

```powershell
.venv\Scripts\python.exe presentation\build_deck.py
```

```powershell
.venv\Scripts\python.exe documentation\build_documents.py
```

**Late data drop** (once received): copy the files to `data\incoming\<drop_id>\`, then:

```powershell
.venv\Scripts\python.exe run_pipeline.py --batch data\incoming\<drop_id>
```

**GUI-only checks** (full step-by-step version with expected values: `documentation/manual_evidence_procedures.md`)

- **VertiPaq Analyzer screenshots:** DAX Studio > *Advanced* > *Import Metrics* > open `powerbi\optimization\measurements\baseline\baseline_model.vpax`, then `...\optimized\optimized_model.vpax`. Screenshot the *VertiPaq Analyzer Metrics* pane for each.
- **BPA screenshots:** open each PBIP in Power BI Desktop: `powerbi\optimization\OlistAnalytics_Baseline\` for before, `powerbi\OlistAnalytics\OlistAnalytics.pbip` for after. Then *External Tools* > *Tabular Editor* > *Tools* > *Best Practice Analyzer*, and screenshot the rule list.
- **Server Timings:** DAX Studio connected to the open model > *Home* > *Server Timings* > run `powerbi\optimization\queries\q06_seller_table.dax` (with *Clear on Run*). Screenshot it on both models.
- **Performance Analyzer:** *Optimize* > *Performance analyzer* > *Start recording* > *Refresh visuals* on the Drilldown page, on both models.
- **Dynamic RLS:**
  - Desktop: *Modeling* > *View as* > *Other user* `manager.south@olist-demo.example` + role *Regional Manager (dynamic)*.
  - Fabric: semantic model *OlistAnalytics* > *Security* > *Test as role*.

## Appendix A - slide flow check (R50)

| Slot in the brief | Deck slide title | Match |
|---|---|---|
| 1 Title and the business question | Title slide with the business question and 3 headline numbers | Yes (name placeholder: R52) |
| 2 Executive summary | Executive summary | Yes |
| 3 Business context and KPIs | Revenue grew 140% in a year, but deliveries broke down at peaks (chart) | Yes |
| 4 Data landscape and data-quality findings | Data: 9 source files, 1.55M rows - quality issues flagged, never hidden (2 tables) | Yes |
| 5 Architecture (Bronze/Silver/Gold diagram) | Architecture: a medallion lakehouse, run locally and in Microsoft Fabric (shape diagram) | Yes |
| 6 Data model and semantic layer | Semantic model: star schema, 49 measures, regional security (model image) | Yes |
| 7 Key insight #1 (with visual) | Insight 1: the Northeast is late 2.1x as often as the Southeast (chart) | Yes |
| 8 Key insight #2 (statistical evidence) | Insight 2: the review gap is significant, large and grows with delay (chart + table) | Yes |
| 9 Dashboard walkthrough | Dashboard: three pages from overview to diagnosis (3 screenshots) | Yes |
| 10 Optimization results (before vs after) | Optimisation: 78% smaller, slowest visual 146x faster, same results (table) | Yes - consider adding the student's screenshots |
| 11 Specialization deep-dive | ML: late orders can be ranked at approval time - the signal is modest (chart) | Yes |
| 12 Recommendations and quantified impact | Recommendations: measured facts kept apart from projections (table) | Yes |
| 13 Risks, limitations and next steps | Risks, limitations and next steps | Yes |
| 14 Appendix: AI-use and reproducibility | AI use and reproducibility | Yes |
