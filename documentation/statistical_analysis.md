# Statistical analysis - does late delivery lower review scores?

Source of every number below: `reports/statistical_analysis/statistical_results.json` (produced by
`src/olist/stats_analysis.py`, notebook `07_statistical_testing.ipynb`).  Nothing here is typed in by hand.

## 1. Business question and hypotheses

Olist's customers rate each order 1-5 stars.  Ratings drive seller visibility and repeat purchases, and delivery
promises are set by the platform, so the question is one the business can act on:

> **Is late delivery (delivered after the promised date) associated with lower review scores?**

| Item | Value |
|---|---|
| H0 | The distribution of review scores is the same for late and on-time delivered orders. |
| H1 | Review scores of late orders are distributed differently (two-sided). |
| Significance level | alpha = 0.05 (two-sided), fixed before the analysis |
| Unit of analysis | one delivered order with a review; when an order had several reviews the latest is kept (551 orders had more than one) |
| Groups | late = `order_delivered_customer_date` > `order_estimated_delivery_date` (date level); on-time otherwise |
| Sample | n = 95,824 orders: 89,443 on time, 6,381 late |

## 2. Descriptives

| Group | n | Mean score | Median | SD |
|---|---|---|---|---|
| On time | 89,443 | 4.29 | 5 | 1.15 |
| Late | 6,381 | 2.27 | 1 | 1.57 |

The dose-response view (EDA, `eda_delay_buckets.csv`): average score is 4.32 for orders delivered 8+ days early, 4.03 on
the promised day, 3.29 at 1-3 days late, 2.10 at 4-7 days late and about 1.7 beyond a week late.

## 3. Assumption checks -> choice of test

| Check | Result | Consequence |
|---|---|---|
| Measurement scale | review_score is ordinal (1-5); late is binary | Rank-based test is the natural primary test |
| Normality (Shapiro-Wilk on 5,000-row samples) | W = 0.648 (on time), 0.741 (late); both p far below 0.05 | Normality rejected; skewness -1.73 vs +0.73 |
| Equal variances (Brown-Forsythe / Levene with medians) | W = 1,341.1, p ~ 1e-291 | Variances differ -> Welch, not Student t |
| Independence | one row per order; 6.1% of orders come from customers with more than one order | Mild clustering; does not change conclusions given the effect size (see limitations) |
| Expected cell counts (chi-square) | minimum expected count 817 | Chi-square approximation valid |

**Primary test: Mann-Whitney U** (two independent groups, ordinal outcome, no normality assumption).  Welch's t-test is
reported only as a robustness check on the mean difference.  The other tests answer different questions about the same
hypothesis, so the conclusion does not rest on any single one.

## 4. Results

| Test | Statistic | p-value | Effect size (95% CI) |
|---|---|---|---|
| Mann-Whitney U (primary) | U = 103,305,546 | p < 1e-300 (below double precision) | Cliff's delta = -0.638 (bootstrap CI -0.651 to -0.626) - *large* (\|delta\| > 0.474) |
| Welch t-test | t = -100.79, df = 6,875.6 | p < 1e-300 | Mean difference -2.02 points (-2.059 to -1.981); Cohen's d = -1.71 |
| Chi-square, late x negative review (1-2 stars) | chi2 = 15,068.9, df = 1 | p < 1e-300 | phi = 0.397; negative-review rate 62.4% vs 9.3%; **risk ratio 6.74 (6.55-6.93)**; risk difference 53.2 pp (52.0-54.4); odds ratio 16.26 (15.38-17.19) |
| Spearman, days late vs score (late orders only) | rho = -0.402, n = 6,381 | p ~ 1e-246 | the later, the worse (dose-response) |
| Logistic regression, P(negative review) | adjusted OR (late) = **17.38 (16.38-18.45)** | p < 1e-300 | controls: log order value, freight share, multi-item, multi-seller, customer region, payment type, month fixed effects; HC1 robust SE; McFadden pseudo-R^2 = 0.170 |
| Ordered logit, full 1-5 scale | coefficient (late) = -2.686 | p < 1e-300 | odds of a higher score are multiplied by 0.068 when late |

Month levels with fewer than 200 orders (2016-09 and 2016-12, 2 orders in total) and the payment type "unknown" are
pooled so that every coefficient has a finite confidence interval; the reference month is 2018-01.

**Decision: reject H0 at alpha = 0.05.**  Late orders receive markedly lower review scores, the effect is large on
every scale, and it persists after adjusting for order value, basket complexity, region, payment type and seasonality.

## 5. Interpretation (plain language)

A late order is about **6.7 times as likely** to receive a 1-2 star review as an on-time order (62% vs 9%).  On
average a late order scores about **two stars lower**.  The longer the delay, the lower the score.

## 6. Limitations - what this does *not* show

* **Association, not causation.** This is observational data.  Unmeasured factors (e.g. product quality problems that
  also delay dispatch, or a seller who is both slow and careless) could contribute.  The adjusted model reduces, but
  cannot remove, this risk.
* **Large-sample significance.** With 95,824 orders almost any difference is "significant"; the conclusion relies on the
  effect sizes and confidence intervals, not on the p-values.
* **Reviews are self-selected.** 768 orders have no review at all; customers who review may differ from those who do not.
* **Clustering.** Repeat customers and multi-order sellers make observations not perfectly independent; seller-clustered
  standard errors would widen the intervals slightly but cannot remove an effect of this size.
* **Definition of late** uses the date the platform promised.  An "early but slow" order counts as on time.

## 7. How this feeds the recommendation

The measured effect (risk ratio 6.74; risk difference 53 pp) is the evidence base for the decision memo.  Any money
figure derived from it in the memo is a **projection** with stated assumptions, kept separate from these measured
results.
