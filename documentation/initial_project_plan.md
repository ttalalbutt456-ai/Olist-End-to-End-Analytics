# Initial project plan (Phase 0)

Written at project start, before any analysis was run.  It records the decisions that shaped the build; the final
state of every requirement is tracked in `requirements_matrix.csv` and `progress_tracker.md`.

## Scope decisions

| Decision | Choice | Reason |
|---|---|---|
| Specialisation track | **Track 5 - ML/DL** | Required by the brief for this submission. |
| ML problem | **Late-delivery prediction** (binary: delivered after the promised date) | The promised date is known at purchase and the outcome is observed later, so the problem can be framed without leakage; it links directly to the core statistical question (late delivery vs review score) and to an operational decision (who to intervene on). Review-score prediction would need post-delivery information; demand forecasting has only ~23 months of history. |
| Prediction moment | Order approval (`order_approved_at`) | The latest moment at which an intervention (seller nudge, carrier upgrade, customer message) is still possible, and the earliest moment the order is confirmed. Everything observed after it is excluded. |
| Statistical question | Do late deliveries lower review scores? | Recommended by the brief; directly quantifiable in money (negative reviews) and links the analysis to the ML use case. |
| Modelling grain | Two facts: `fact_order_items` (line) and `fact_orders` (order) | Payments and reviews are order-level; putting them on the line fact would double count. |
| Platform | Microsoft Fabric (Lakehouse, Data Factory pipeline, notebooks, Direct Lake, MLflow) as the target; a local reproduction (pandas + delta-rs, Power BI Desktop, local MLflow) | Fabric access is not available at project start (see `environment_audit.md`). Everything Fabric-specific is built as deployable code; everything that can run locally is run locally and labelled as such. |

## Phases

| Phase | Work | Exit check |
|---|---|---|
| 0 | Requirements matrix, environment audit, plan, dataset download | Matrix covers every requirement in the brief; data checksummed |
| 1 | Bronze ingestion with contract + reconciliation | Row counts equal an independent count for all 9 files |
| 2 | Profiling, Silver cleaning, Great Expectations | GX suites run; failures explained, not hidden |
| 3 | Gold star schema | Row-count/RI/grain tests pass |
| 4 | EDA + hypothesis test | Assumptions, effect size, CI, caveats documented |
| 5 | ML: baselines → LightGBM → MLP, SHAP, leakage audit, MLflow | Chronological test set touched once; all runs logged |
| 6 | Power BI semantic model (measures, RLS), 3-page report | Model refreshes; RLS roles return the expected subsets |
| 7 | Optimisation: baseline vs optimised model, measured | Size and timings measured on the engine, not estimated |
| 8 | Memo, appendix, deck, viva prep, AI log, reproducibility | Page limits verified on rendered PDFs |
| 9 | Late data drop readiness | Append batch + schema drift tested; real drop pending |
| 10 | Final QA | Tests, notebooks, links and numbers cross-checked |

## Known risks at start

1. **Fabric access** - no work/school account signed in. Mitigation: deployable code + local reproduction; ask the student.
2. **DAX Studio / Tabular Editor not installed** - free tools; need the student's approval to download.
3. **Slow network** (~20-200 kB/s) - long installs; PyTorch has an sklearn MLP fallback that is labelled if used.
4. **Late data drop not yet released** - mechanism built and tested on synthetic batches only; never presented as the real drop.
