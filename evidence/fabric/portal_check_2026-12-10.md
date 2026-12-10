# Fabric portal check - 2026-12-10 (by the AI agent)

**Browser:** the Claude desktop app's built-in browser, using its existing Fabric session. The Chrome extension was not connected.
**Times:** UTC (the portal shows local time, UTC+5).
**Changes:** none were made in Fabric. No screenshots were saved: the portal header shows the signed-in account.

## Verified in the portal

| Check | Result |
|---|---|
| Workspace *Olist Analytics* opens; labelled "Microsoft Fabric trial workspace" | Yes |
| Items listed | 12: Lakehouse `lh_olist` + SQL analytics endpoint, 5 notebooks `nb_01`-`nb_05`, report *Olist Analytics Report*, ML model `olist-late-delivery-classifier`, experiment `olist-late-delivery-prediction`, semantic model *OlistAnalytics*, pipeline `pl_ingest_olist_bronze` |
| Pipeline `pl_ingest_olist_bronze` | Status icon: succeeded; "Refreshed" 2026-12-09 21:27:30 UTC (matches the REST job history: run Completed 21:17-21:27 UTC) |
| Report URL resolves to its first page | Yes (`.../reports/<id>/executive_summary`) |

## Not verified

Fabric showed "You need to verify your identity - authenticate yourself again". Continuing opens a sign-in pop-up, and the built-in browser only allows pop-ups from the user's own click. So the following were not checked:

- **Report visuals:** they stayed on loading placeholders behind the dialog.
- **The MLflow experiment's run list and the ML model's versions:** the dialog blocks every click.
- **Pipeline run history detail:** blocked the same way.
- **The semantic model's *Security -> Test as role*:** blocked the same way.

## Side effect observed

The semantic model's "Refreshed" time changed from 2026-12-09 22:25:35 UTC to 2026-12-10 09:50:59 UTC while the report was open. This is most likely Direct Lake's automatic update when a report is opened; the agent did not confirm the cause. Nothing was written to the lakehouse, so the data is unchanged.

## To complete

Done by the student: click *Continue* on the dialog in your own browser and sign in. Then check, and screenshot with the account name cropped out:

1. the report's 3 pages;
2. the experiment's runs and the registered model version;
3. the pipeline's run history;
4. *Test as role* (see `documentation/manual_evidence_procedures.md`).
