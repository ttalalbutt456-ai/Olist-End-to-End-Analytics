# Model comparison

Test = orders purchased Apr-Aug 2018 (never used for training, tuning or threshold choice). Selection metric: mean PR-AUC over three rolling-origin windows (2017Q3, 2017Q4, 2018Q1), each predicted by a model fitted only on earlier orders. `valid_*` = pooled out-of-fold predictions of those windows (where the threshold is set). CIs: paired bootstrap over test orders (500 resamples).

| model | mean_cv_pr_auc | cv_window_pr_auc | valid_pr_auc | valid_roc_auc | test_pr_auc | test_roc_auc | test_precision | test_recall | test_f1 | test_accuracy | test_recall_at_top10pct | test_precision_at_top10pct | threshold | selected | test_pr_auc_ci | test_roc_auc_ci | pr_auc_diff_vs_logreg_ci | test_pr_auc_lift |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline_random | 0.0823 | [0.0338, 0.0823, 0.1307] | 0.0901 | 0.4966 | 0.0452 | 0.5057 | 0.0445 | 0.9810 | 0.0851 | 0.0674 | 0.1042 | 0.0460 | 0.0249 | False | [0.0422, 0.0484] | [0.4911, 0.5223] | [-0.0668, -0.0493] | 1.0215 |
| logistic_regression | 0.1234 | [0.0576, 0.1011, 0.2115] | 0.1512 | 0.6140 | 0.1021 | 0.7417 | 0.0674 | 0.8951 | 0.1254 | 0.4481 | 0.2498 | 0.1104 | 0.4940 | False | [0.0933, 0.1132] | [0.7303, 0.7526] | [0.0, 0.0] | 2.3111 |
| decision_tree | 0.1251 | [0.0462, 0.113, 0.2161] | 0.1723 | 0.6476 | 0.0594 | 0.5890 | 0.0640 | 0.3906 | 0.1099 | 0.7205 | 0.1443 | 0.0638 | 0.7113 | False | [0.0551, 0.0642] | [0.5719, 0.6045] | [-0.0513, -0.0371] | 1.3437 |
| gradient_boosting_lightgbm | 0.1840 | [0.081, 0.1525, 0.3184] | 0.2489 | 0.7300 | 0.0867 | 0.6870 | 0.0710 | 0.6355 | 0.1277 | 0.6162 | 0.2315 | 0.1023 | 0.1165 | True | [0.0795, 0.0954] | [0.6737, 0.6994] | [-0.022, -0.0089] | 1.9606 |
| neural_network_mlp | 0.1792 | [0.0703, 0.1402, 0.327] | 0.2090 | 0.6884 | 0.0945 | 0.7275 | 0.0654 | 0.8951 | 0.1220 | 0.4303 | 0.2301 | 0.1017 | 0.5642 | False | [0.0873, 0.1035] | [0.7162, 0.7389] | [-0.0124, -0.0035] | 2.1375 |
