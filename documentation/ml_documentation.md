# Track 5 (ML/DL) - late-delivery prediction

Sources: `artifacts/metrics/ml_results.json`, `model_comparison.csv`, `cv_search_*.csv`, `shap_results.json`,
`reports/model_evaluation/leakage_audit.json`, MLflow runs in `artifacts/experiment_tracking/mlruns`
(experiment `olist-late-delivery-prediction`).  Code: `src/olist/features.py`, `src/olist/ml.py`; notebooks 08-13.

## 1. Problem definition

| Item | Choice | Reason |
|---|---|---|
| Question | Will an order be delivered **after the date promised to the customer**? | Late delivery is strongly associated with 1-2 star reviews (risk ratio 6.7, `statistical_analysis.md`) |
| Prediction moment | **When the payment is approved** | Early enough to act (prioritise hand-over, choose carrier, warn the customer) |
| Unit / target | one delivered order; `is_late` = delivered date > estimated date | 96,470 delivered orders, 6.77% late |
| Type | Binary classification, imbalanced | Accuracy is misleading (93% by always predicting "on time"), so the primary metric is **PR-AUC** (average precision), with ROC-AUC and recall/precision in the top 10% riskiest orders as operational metrics |

## 2. Features (44, all known at approval time)

* **Order and basket** (from checkout): promised days, approval delay, seller hand-over window, items, sellers, products,
  value, freight, freight share, installments, payment methods/type, weights, volume, photos.
* **Geography**: customer/seller state and region, haversine distance, same-state flag, coordinates.
* **Calendar**: purchase month, weekday, hour, weekend.
* **Point-in-time history** (only orders **delivered strictly before** this order's purchase time, Bayesian-smoothed):
  seller and lane (seller state -> customer state) late rates and volumes, customer-state late rate, lane mean delivery
  days, **promise margin** (promised days minus the lane's historical mean), seller mean hand-over days, platform-wide
  late rate of deliveries completed in the last 14 days, order volume in the last 7 / 30 days.
* **Tie rules** (so that the features do not depend on the order in which rows are read): the order's *main* item,
  which sets its seller, seller state, lane and main category, is the most expensive item, then the lowest
  `order_item_id`; the main payment type is the largest payment, then the lowest `payment_sequential`; orders placed at
  the same second count each other in the 7- and 30-day volumes.

## 3. Leakage audit

| Removed or controlled | Why |
|---|---|
| Actual delivery date, delivery/delay days | define the target |
| Carrier hand-over date and anything derived from it | happens after approval |
| Order status, reviews | known only at the end of the order lifecycle (reviews are partly *caused* by lateness) |
| Historical rates computed on the full data | would contain future outcomes -> replaced by point-in-time aggregates |
| Random split | would train on the future -> time-ordered evaluation |
| Raw IDs (order, customer, seller) | memorisation |
| Assumption kept: `shipping_limit_date` | seller deadline set by the platform at confirmation; assumed known at approval |
| Disclosed: label maturity | the last ~3-4 weeks before each cut-off have labels that production would not yet know |

**Programmatic checks** (recorded in `leakage_audit.json`, enforced with assertions and tests): no forbidden column in
the feature list; every fold and the test period are strictly later than their training data; no order in both train and
test; the strongest single feature has ROC-AUC 0.648 (`orders_last_7d`) - nothing is suspiciously predictive (> 0.9).

**Leakage demonstration**: the same LightGBM trained *with* the two forbidden delivery/hand-over durations reaches test
ROC-AUC **0.992** and PR-AUC **0.942** - an impressive-looking but useless model, because those values do not exist
when the prediction is needed.

## 4. Evaluation design (final protocol)

| Part | Orders | Late rate |
|---|---|---|
| Development data (all purchases before 2018-04-01) | 64,320 | 7.95% |
| Rolling window 1: Jul-Sep 2017 (model fitted on orders before Jul 2017) | 12,215 | 3.37% |
| Rolling window 2: Oct-Dec 2017 (fitted on orders before Oct 2017) | 17,279 | 8.69% |
| Rolling window 3: Jan-Mar 2018 (fitted on orders before Jan 2018) | 20,627 | 12.88% |
| **Test: Apr-Aug 2018** - used only for the final report | 32,150 | 4.42% |

1. Every model family is tuned on the **mean PR-AUC of the three rolling windows** (each window predicted by a model
   that only saw earlier orders).
2. The best configuration is **refitted on all development data** and scored once on the test period.
3. The decision threshold is the F1-optimal threshold on the pooled out-of-fold window predictions; test never
   influences it.
4. Test uncertainty: **paired bootstrap** over test orders (500 resamples) gives 95% CIs for each model and for its
   difference to logistic regression.

## 5. Results

| Model (tuned settings) | Mean CV PR-AUC (windows) | Test PR-AUC [95% CI] | Test ROC-AUC [95% CI] | PR-AUC minus log. regression [95% CI] | Late orders caught in top 10% riskiest | Precision in top 10% |
|---|---|---|---|---|---|---|
| No-skill (random scores) | 0.082 (0.034 / 0.082 / 0.131) | 0.045 [0.042, 0.048] | 0.506 [0.491, 0.522] | -0.057 [-0.067, -0.049] | 10.4% | 4.6% |
| **Logistic regression** (C = 0.05, balanced) | 0.123 (0.058 / 0.101 / 0.211) | **0.102 [0.093, 0.113]** | **0.742 [0.730, 0.753]** | - | **25.0%** | **11.0%** |
| Decision tree (depth 10, min leaf 200) | 0.125 (0.046 / 0.113 / 0.216) | 0.059 [0.055, 0.064] | 0.589 [0.572, 0.605] | -0.043 [-0.051, -0.037] | 14.4% | 6.4% |
| **LightGBM** (31 leaves, min child 50, 200 trees) - *selected by CV* | **0.184** (0.081 / 0.152 / 0.318) | 0.087 [0.080, 0.095] | 0.687 [0.674, 0.699] | -0.015 [-0.022, -0.009] | 23.2% | 10.2% |
| Neural network (PyTorch MLP 64-32, dropout 0.3, 3 epochs) | 0.179 (0.070 / 0.140 / 0.327) | 0.094 [0.087, 0.103] | 0.727 [0.716, 0.739] | -0.008 [-0.012, -0.004] | 23.0% | 10.2% |

Test prevalence is 4.42%, so a PR-AUC of 0.102 is **2.3 times** the no-skill level (LightGBM 2.0x, neural network
2.1x, decision tree 1.3x).

### What the results say

1. **All four models beat the no-skill reference** on test (CIs do not overlap), but the signal available at approval
   time is **modest**: the best test ROC-AUC is 0.74.  Most late deliveries are caused by events after approval
   (carrier problems, regional disruptions) that no order-level feature can see.
2. **Cross-validation and test disagree.**  CV ranks LightGBM and the neural network clearly ahead (0.184 / 0.179 vs
   0.123), yet on the Apr-Aug 2018 test period the strongly regularised **logistic regression is significantly better
   than both** (the CIs of the differences exclude zero).  The late rate moved from 3.4% to 12.9% across the three CV
   windows and fell to 4.4% in test: the flexible models learned patterns of the high-disruption periods (LightGBM's top
   SHAP feature, `orders_last_7d`, is a demand-surge signal) that did not repeat.
3. **Protocol vs. recommendation.**  By the protocol fixed before the final run, the selected model is **LightGBM** (best CV).  The
   project does **not** switch the selected model because of the test result - choosing on test would make the test
   estimate optimistic.  The recommendation is instead: pilot the risk score with logistic regression *and* LightGBM in
   shadow mode on new orders (e.g. the instructor's late data drop or later months) and adopt whichever ranks better
   there.  Both catch about a quarter of late orders in the 10% riskiest (vs 10% at random).
4. **The decision tree is weak** on test (ROC-AUC 0.589, below the project's own 0.6 sanity bar; this is kept as a
   visible expected-failure test rather than hidden).
5. **Thresholds do not transfer well.**  Thresholds chosen on the pooled CV windows (late rate about 9%) flag many more
   orders than needed in the calmer test period (e.g. logistic regression: recall 0.90, precision 0.07).  Operationally
   a fixed review capacity (top-k% riskiest) is more robust than a probability threshold; calibration on recent data is
   a next step.

### History of the model-development attempts (all logged in MLflow and kept)

| Attempt | Protocol | Test PR-AUC: log. reg. / tree / LightGBM | MLflow tag `protocol_stage` |
|---|---|---|---|
| 1 | single validation quarter (Jan-Mar 2018), 39 features | 0.086 / 0.056 / 0.084 | `stage1_superseded_single_quarter_validation` |
| 2 | same + 5 new point-in-time features (44) | 0.085 / 0.046 / 0.072 | `stage2_superseded_..._plus_5_features` |
| 3 | rolling-origin CV over 3 quarters + refit on all development data | 0.102 / 0.059 / 0.083 | `stage3_superseded_row_order_dependent_features` |
| 4 (final) | same protocol and search space; features no longer depend on the order of the input rows | 0.102 / 0.059 / 0.087 | `stage4_final_order_invariant_features` |

Attempt 1 tuned everything on a single quarter that turned out to be the most disrupted period in the data (late rate
12.9%).  The change of protocol was motivated by that observation.  The test period had been scored in attempts 1
and 2 before the final protocol, and in attempt 3 before the feature fix, so **the final test figures are not a perfectly untouched estimate** (a mild "garden of forking
paths" effect).  This is disclosed rather than hidden; the paired bootstrap CIs and the fact that the protocol was fixed
before the final run limit, but do not remove, that bias.

Attempt 4 was not a reaction to the test result.  Running the same code in Microsoft Fabric showed that two tie-breaks
in the feature code depended on the order in which the rows were read (`fabric_deployment.md`, problem 12; evidence
`evidence/ml/feature_row_order_test.txt`).  Locally the fix changed 658 feature values (`orders_last_7d` for 543 orders,
`seller_orders_last_30d` for 115); the protocol, search space and seeds were unchanged.  Even this small change moved the
CV choice of LightGBM (now 31 leaves, min child samples 50; before 15 and 200) and of
the network (3 epochs; before 5): neighbouring configurations score almost the same in CV, so the chosen
settings are not stable, while the conclusions in this section did not change.  The test period has now been scored in four
attempts.  The superseded results are kept in `evidence/ml/stage3_superseded/`.

## 6. Explainability (SHAP)

* **LightGBM, TreeExplainer** on 3,000 test orders.  SHAP values reproduce the model's log-odds output exactly
  (maximum additivity error 1.0e-14).  Top drivers by mean |SHAP|: `orders_last_7d`, `promise_margin_days`, `lane_prior_mean_delivery_days`, `customer_state`, `seller_prior_mean_handover_days`, `cstate_prior_late_rate`, `platform_late_rate_14d`, `estimated_delivery_days`, `distance_km`, `main_category`.
* **Neural network, GradientExplainer** (expected gradients) on 600 test orders: top drivers `promise_margin_days`, `lane_prior_mean_delivery_days`, `customer_state`, `platform_late_rate_14d`, `lane_prior_deliveries`, `same_state`, `estimated_delivery_days`, `orders_last_7d`, `seller_prior_mean_handover_days`, `seller_state`.
* **7 of the top-10 features are shared** by the two very different models - the conclusions do not depend on one
  model's quirks.
* Business reading: lateness risk is highest when the **promise is tight for the route** (small promise margin, long
  lanes, remote customer states), when **demand surges** and when the **platform is already congested** (high recent
  late rate), and for **sellers who hand over slowly**.  The promise margin is directly controllable by Olist (it sets
  the estimate).
* Plots: `artifacts/plots/ml/shap_*.png` (bar, beeswarm, dependence, waterfall for the highest- and lowest-risk orders).

## 7. MLflow tracking

Local MLflow file store (`artifacts/experiment_tracking/mlruns`, experiment `olist-late-delivery-prediction`): one
run per model per attempt with parameters, CV and test metrics, the model artifact, the search table and plots, plus a
summary run with the comparison and leakage audit.  The notebook re-execution adds further runs with identical
settings.  In Fabric, `fabric/notebooks/nb_05_ml_late_delivery_mlflow.py` runs the same code against the
workspace-hosted MLflow (ML experiment item `olist-late-delivery-prediction`) and registers the selected model as the
ML model item `olist-late-delivery-classifier`.  It was run on the student's Fabric trial; the run status, the
Fabric-versus-local comparison of the scores and the package versions Fabric used are in `fabric_deployment.md`
(section 2.5) and `evidence/fabric/`.  Fabric builds the same dataset (identical in every value) and reproduces the CV
and test scores of the baseline, logistic regression, decision tree and LightGBM exactly, selecting the same model;
only the neural network differs, because Fabric's Python 3.13 has no build of the local PyTorch 2.4.1 and it used a
newer release.  The results in this document are the local ones.

## 8. Limitations and next steps

* Two years of data, one marketplace, few disruption episodes - the model has seen few "regimes".
* No carrier, weather or logistics-capacity data; these would likely add more signal than further model tuning.
* Probabilities are not calibrated for the current late rate; use rankings (top-k) or recalibrate monthly.
* Retrain monthly with a label-maturity gap; monitor PR-AUC on matured orders and the late rate per region.
* Validate on the late data drop when it arrives (move the test window forward; do not reuse Apr-Aug 2018).
* **Reproducibility across engines.**  The features must not depend on the order in which the rows are read: the
  Fabric run (Spark) exposed tie-breaks that did, and they were fixed (section 5, attempt 4).  A Fabric re-build of
  the dataset now equals the local one value for value, and `tests/test_feature_row_order.py` rebuilds it from
  shuffled tables on every test run.
