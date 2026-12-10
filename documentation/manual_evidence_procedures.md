# Manual evidence procedures (for the student)

The brief asks for **screenshots of your own model's metrics**: before/after model size, query time and the Tabular Editor BPA rules you fixed. The existing optimisation evidence was produced by the AI agent operating this laptop. This guide lets you capture it yourself and verify the dynamic RLS role through the interfaces.

The expected values below come from the automated runs. **If your screen shows a different number, record what you see.** Never edit a screenshot or a number to match this guide; tell the agent instead, so the documents can be corrected.

## 0. Before you start

**Save everything in** `evidence\optimization\student\` (create the folder). Use these file names:

| File | Shows |
|---|---|
| `01_vertipaq_baseline.png` / `02_vertipaq_optimized.png` | Model size (VertiPaq Analyzer) |
| `03_bpa_baseline.png` / `04_bpa_optimized.png` | Tabular Editor Best Practice Analyzer |
| `05_server_timings_q06_baseline.png` / `06_server_timings_q06_optimized.png` | DAX Studio Server Timings |
| `07_perf_analyzer_baseline.png` / `08_perf_analyzer_optimized.png` | Performance Analyzer |
| `09_rls_desktop_*.png`, `10_rls_fabric_*.png` | Regional security checks (sections 5 and 6) |

**The two models:**
- **Baseline (before):** `powerbi\optimization\OlistAnalytics_Baseline\OlistAnalytics.pbip`
- **Optimised (after):** `powerbi\OlistAnalytics\OlistAnalytics.pbip`

Both read the Parquet files in `data\gold\powerbi\` through the parameter `GoldFolder`. If Desktop reports a missing folder, set it under *Transform data > Edit parameters*.

**Tools** (portable copies, not on Power BI's *External Tools* ribbon):
- DAX Studio 3.6.2: `D:\olist-analytics-ext\tools\DaxStudio\DaxStudio.exe`
- Tabular Editor 2.29: `D:\olist-analytics-ext\tools\TabularEditor2\TabularEditor.exe`

**Privacy:** crop out the account name in Power BI's title bar and anything personal in the Windows taskbar. Use *Win + Shift + S* (Snipping Tool) to capture only the window or pane.

**Work on one model at a time.** Open it, do sections 1-4, close it, then repeat for the other.

## 1. Model size - VertiPaq Analyzer (DAX Studio)

1. Open the model's `.pbip` in Power BI Desktop. If visuals show no data, click *Home > Refresh* and wait.
2. Start `DaxStudio.exe`. In the *Connect* dialog choose **PBI / SSDT Model**, pick the open file *OlistAnalytics*, then *Connect*. The status bar shows `localhost:<port>`; note the port for section 3.
3. Ribbon *Advanced* > **View Metrics**. The *VertiPaq Analyzer Metrics* pane opens.
4. Open its **Summary** tab, which shows *Total Size*, and screenshot it. Then open the **Tables** tab sorted by *Total Size* and take a second screenshot if you like.
5. Expected (automated run): baseline about **103.9 MB, 105 columns**; optimised about **22.5 MB, 58 columns**. DAX Studio shows MB as 2^20 bytes.

The saved exports can be opened without Desktop (*Advanced > Import Metrics*):
- `powerbi\optimization\measurements\baseline\baseline_model.vpax`
- `powerbi\optimization\measurements\optimized\optimized_model.vpax`

Live metrics from your own session are the stronger evidence.

## 2. Query time - DAX Studio Server Timings

1. In the same DAX Studio window: *Home* > **Server Timings** (the button stays highlighted), and *Home* > **Clear on Run**, so each run starts with a cold cache.
2. *File > Open* > `powerbi\optimization\queries\q06_seller_table.dax`.
3. *Run* (F5). On the baseline this takes about **35 s**; on the optimised model about **0.2 s**.
4. Open the **Server Timings** tab at the bottom. It shows *Total*, *SE CPU*, *FE* / *SE* split and the storage-engine queries. Screenshot the whole tab.
5. Run it twice more and note the spread; timings vary between runs.

## 3. BPA rules fixed - Tabular Editor 2

1. Start `TabularEditor.exe`. *File > Open > From DB...*, server `localhost:<port>` (the port from section 1), *OK*, then pick the database.
2. Load Microsoft's rules once: *Tools > Manage BPA Rules... > Add... > Include Rule File from local file* > `powerbi\optimization\bpa\BPARules.json` (71 rules).
3. *Tools* > **Best Practice Analyzer** (F10) > refresh. Screenshot the list with its item count.
4. Expected from the command-line runs (`reports\optimization\bpa_comparison.csv`): baseline **332** findings; optimised **18**, all documented exceptions in `powerbi\optimization\bpa\bpa_exceptions.csv`.

   The comparison also lists the optimised model's state before the fixes (76 findings). That version is not kept as a separate file, so it cannot be screenshotted now. Say so if asked.
5. Do **not** save the model from Tabular Editor (*File > Save*). Close Tabular Editor without saving.

## 4. Visual time - Power BI Performance Analyzer

1. In Desktop: *Optimize* > **Performance analyzer** > **Start recording**.
2. Go to the **Drilldown** page and click **Refresh visuals**. Wait until every visual has finished; on the baseline the seller table takes about **70 s**.
3. Expand **Seller performance (sorted by revenue)** so *DAX query*, *Visual display* and *Other* are visible. Screenshot the pane.
4. *Stop*. Optionally *Export* the JSON next to the screenshot.
5. Expected: baseline about **70.6 s** total for that visual; optimised about **1.1 s**.

## 5. Dynamic RLS - Power BI Desktop

The role **Regional Manager (dynamic)** keeps the regions mapped to `USERPRINCIPALNAME()` in `security_user_region` and filters `dim_customer` to them. The 5 static roles were already tested with engine enforcement. Only this dynamic role still needs an interface check.

1. Open the optimised model `powerbi\OlistAnalytics\OlistAnalytics.pbip`.
2. *Modeling* > **Manage roles**. Confirm the 6 roles and read the dynamic role's DAX on `dim_customer` and `security_user_region`. Close.
3. *Modeling* > **View as** > tick **Other user**, type `manager.south@olist-demo.example`, tick **Regional Manager (dynamic)**, then *OK*. A yellow "Now viewing as" bar appears.
4. Check the *Total Revenue* and *Total Orders* cards on the *Executive Summary* page, with no slicer selected, against the expected values below (from `reports\optimization\rls_test_results_optimized.csv`; same measures). Cards may show rounded values such as 2.28M. Screenshot with the yellow bar visible as `09_rls_desktop_south.png`.

| Other user | Expected regions | Revenue | Orders |
|---|---|---|---|
| `manager.south@olist-demo.example` | South only | 2,279,510.90 | 14,000 |
| `manager.northeast@olist-demo.example` | Northeast only | 1,872,583.31 | 9,305 |
| `director.national@olist-demo.example` | all 5 regions | 15,735,527.03 | 98,207 |
| `unknown.person@olist-demo.example` | none (blank) | 0 | 0 |

5. Repeat step 3 for the other users. The *unknown.person* row shows that a user without a mapping sees nothing.
6. *View as* > **Stop viewing**. Do not save the file.

## 6. RLS - Fabric (*Test as role*)

1. Complete the portal sign-in first: open app.fabric.microsoft.com, and if *You need to verify your identity* appears, click **Continue** and sign in. The agent could not do this step (`evidence\fabric\portal_check_2026-12-10.md`).
2. Workspace *Olist Analytics* > semantic model **OlistAnalytics** > *...* (More options) > **Security**. In the newer web modelling view: open the model, then *Manage roles*.
3. Pick **Region - South** > *...* > **Test as role**. The report opens filtered: only South should appear (revenue about 2.28M, 14,000 orders). Screenshot as `10_rls_fabric_region_south.png`.
4. Dynamic role: choose **Regional Manager (dynamic)** and *Test as role*. Without "Now viewing as" another person, the service evaluates `USERPRINCIPALNAME()` as **your own account**. Your account is not in `security_user_region`, so the expected result is **no data**: the deny-by-default case. Screenshot as `10_rls_fabric_dynamic_self.png`.
   - The demo addresses (`*@olist-demo.example`) are not real users in your tenant, so they cannot be selected under "Now viewing as".
   - To see a region under the dynamic role in Fabric, a row mapping your own address to a region would have to be added to `security_user_region`. That changes data. Don't do it without discussing it with the agent first.
5. Close the test view.

## 7. Fabric portal evidence (report, pipeline, MLflow)

After the sign-in in section 6, step 1:

1. **Report:** open *Olist Analytics Report* and check the pages *Executive Summary*, *Drilldown* and *Diagnostics* all render. Screenshot each as `evidence\fabric\portal_report_page1.png` etc.
2. **Pipeline:** `pl_ingest_olist_bronze` > *Run history* (or the *Monitor* hub). The latest run should be **Succeeded**, 2026-12-09 21:17-21:27 UTC (shown in local time). Screenshot it.
3. **MLflow:** open the experiment `olist-late-delivery-prediction`. Check the runs list and the metrics of the LightGBM run, then open the ML model `olist-late-delivery-classifier` and check it has a version. Screenshot both.

## 8. After capturing

Tell the agent which files you saved. It can then:
- add the screenshots to slide 10 and the optimisation report;
- update `compliance_audit_matrix.csv` (R21, R31, R32);
- record in `ai_usage_log.md` that you captured these yourself.

If a number differs from this guide, report the difference; the documents will be corrected to what you measured.
