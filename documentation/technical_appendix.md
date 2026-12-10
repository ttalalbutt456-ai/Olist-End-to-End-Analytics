# Technical appendix - Olist end-to-end analytics (Track 5: ML/DL)

*Companion to the decision memo and the 14-slide deck. Full detail: documentation/ (architecture, data dictionary, data quality, statistics, ML, optimisation, reproducibility).*

## 1. Architecture and environment

Medallion lakehouse on Delta tables. **Bronze**: the 9 CSVs as text plus lineage (_batch_id, _source_file, _ingested_at). **Silver**: typed, deduplicated, latest batch wins per key, dq_* flags. **Gold**: star schema and ML features. **Deployed to Microsoft Fabric** (trial): lakehouse, pipeline ForEach > Copy > 4 notebooks (run completed), Direct Lake model, Fabric MLflow (run completed); Fabric tables equal the local ones in 46/46 checks. Results below come from the local run: Python 3.11, pandas 2.1.4, deltalake 0.22.3, Great Expectations 1.3.5, scikit-learn 1.5.2, LightGBM 4.5.0, PyTorch 2.4.1+cpu, SHAP 0.46.0, MLflow 2.17.2, Power BI Desktop (Import mode).

## 2. Data transformations and quality

* Bronze: 1,550,922 rows; each file's count reconciled with an independent CSV count; SHA-256 per file; UTF-8 byte-order mark stripped.
* Silver: 261,831 exact duplicate geolocation rows removed; latest review kept per order; date-sequence problems flagged, never corrected; no imputation.
* Gold: is_late = delivered date > promised date; is_negative_review = score <= 2; customer region from state; Unknown member (key -1) for orphan keys.
* Great Expectations: 97 expectations, 95 passed; the 2 failures are documented Silver issues (duplicate reviews 1.1%, carrier date before purchase 0.17%).

## 3. Star schema and semantic model

| Table | Grain | Rows | Keys |
|---|---|---|---|
| fact_orders | one order | 99,441 | order_key; customer, purchase/delivered date keys |
| fact_order_items | one order line | 112,650 | order_item_key; customer, seller, product, date |
| dim_customer / dim_seller | customer / seller | 99,442 / 3,096 | surrogate key, Unknown -1 |
| dim_product / dim_date | product / day | 32,952 / 1,096 | product_key / date_key (yyyymmdd) |

7 single-direction many-to-one relationships (delivered-date one inactive, used by one USERELATIONSHIP measure), 49 measures with descriptions and folders, 6 RLS roles on customer region (5 static, 1 dynamic via USERPRINCIPALNAME and a mapping table): 26/26 RLS checks passed against the running engine (dynamic role verified by evaluating its filter expression; the Desktop engine cannot impersonate cloud users).

## 4. Statistical methodology

H0: review scores have the same distribution for late and on-time orders; H1: they differ (two-sided, alpha = 0.05); unit = delivered order with its latest review. Scores are ordinal and non-normal (Shapiro-Wilk p ~ 0; Brown-Forsythe rejects equal variances), so Mann-Whitney U is primary with Cliff's delta and a bootstrap CI; Welch's t, chi-square on 1-2 star share (risk ratio, odds ratio), logistic regression with HC1 errors and month fixed effects, and an ordered logit as robustness checks. Result: Cliff's delta -0.64 [-0.651, -0.626], adjusted OR 17.4; H0 rejected.

## 5. ML methodology and evaluation

Target: is_late, predicted when the payment is approved. 44 features known at that moment; history features (seller, lane, state late rates and delivery times, recent platform load) use only orders delivered strictly earlier. Leakage controls: forbidden-column check, chronological folds, no shared orders, strongest single feature ROC-AUC < 0.9; a model given the forbidden delivery dates reaches ROC-AUC 0.99. Protocol: hyper-parameters chosen on the mean PR-AUC of 3 rolling quarters (Jul 2017-Mar 2018), refit on all orders before Apr 2018 (64,320), reported on Apr-Aug 2018 (32,150 orders, 4.4% late); 95% CIs by paired bootstrap (500 resamples).

| Model | CV PR-AUC | Test PR-AUC [95% CI] | Test ROC-AUC | Late orders in top 10% |
|---|---|---|---|---|
| No-skill (random) | 0.082 | 0.045 [0.042, 0.048] | 0.506 | 10.4% |
| Logistic regression | 0.123 | 0.102 [0.093, 0.113] | 0.742 | 25.0% |
| Decision tree | 0.125 | 0.059 [0.055, 0.064] | 0.589 | 14.4% |
| LightGBM (selected by CV) | 0.184 | 0.087 [0.080, 0.095] | 0.687 | 23.2% |
| Neural network (PyTorch MLP) | 0.179 | 0.094 [0.087, 0.104] | 0.727 | 23.0% |

CV ranked LightGBM first, but logistic regression was significantly better on test (the CI of the difference excludes 0): flexible models learned the 2017-18 disruption peaks. The selection rule was not changed after seeing the test; three earlier, superseded attempts are disclosed and logged. SHAP (TreeExplainer; GradientExplainer for the MLP, 7 of the top 10 shared): demand surge, promise margin vs. lane history, lane delivery time, customer state, seller hand-over time. All runs are tracked in an MLflow file store; in Fabric, in the workspace MLflow (run completed).

## 6. Power BI optimisation evidence (measured in Power BI Desktop)

| Metric | Before | After | Change |
|---|---|---|---|
| Model size (storage DMVs) | 103.9 MB | 22.5 MB | -78% |
| Columns | 105 | 58 |  |
| 8 visual queries, cold cache (sum of medians) | 37,235 ms | 970 ms | -97% |
| Seller table query | 35,180 ms | 241 ms |  |
| Repeat refresh (median) | 8.9 s | 8.5 s |  |
| Tabular Editor BPA findings (standard rules) | 332 | 18 |  |
| Seller table visual (Performance Analyzer) | 70.6 s | 1.1 s |  |

Changes: 47 unused columns removed, calculated columns and the bi-directional filter removed, measures rewritten (column predicates, DIVIDE), fixed-decimal types, IsAvailableInMdx off on hidden columns, then the BPA findings fixed (the 18 left are documented exceptions). 48/48 common measures return identical values. A DAX Studio VertiPaq export confirms the sizes (within 0.01%). Refresh time did not improve. DAX Studio Server Timings not captured.

## 7. Reproducibility

download_data.py (checksums) > run_pipeline.py > notebooks/build_notebooks.py (13 notebooks) > pytest > presentation/build_deck.py and documentation/build_documents.py. Seed 42 for NumPy, PyTorch and LightGBM; versions frozen in evidence/execution_logs/pip_freeze.txt. Tests: 72 passed, 1 xfailed (the expected failure is the decision tree's ROC-AUC below 0.6, kept visible).

*Generated by documentation/build_documents.py from the result files - do not edit by hand.*
