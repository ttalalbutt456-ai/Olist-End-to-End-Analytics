"""Stage 4B - Statistical testing of the business question.

Research question: is late delivery associated with lower customer review scores?

Unit of analysis: one delivered order with a review (latest review per order).
* Primary test: Mann-Whitney U (review score is ordinal 1-5, heavily skewed -> non-parametric),
  effect size = rank-biserial correlation (+ bootstrap 95% CI) and Cliff's delta.
* Secondary test: chi-square test of independence, late x negative review (score <= 2),
  effect size = phi / Cramer's V, risk ratio and risk difference with 95% CIs.
* Robustness: Welch t-test on means (large-n CLT), Spearman dose-response on delay days,
  multivariable logistic regression controlling for observable confounders.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats

from .config import ARTIFACTS_DIR, RANDOM_SEED, REPORTS_DIR
from .eda import build_views, load_gold
from .utils import get_logger, write_json
from .viz import INK_2, SERIES, STATUS, plt, save

log = get_logger("stats")
OUT = REPORTS_DIR / "statistical_analysis"
PLOTS = ARTIFACTS_DIR / "plots" / "stats"


def analysis_frame() -> pd.DataFrame:
    g = load_gold()
    fo, _ = build_views(g)
    df = fo[fo["is_delivered"] & fo["has_review"]].copy()
    df["review_score"] = df["review_score"].astype(int)
    df["late"] = df["is_late"].astype(int)
    df["negative"] = (df["review_score"] <= 2).astype(int)
    df["log_order_value"] = np.log1p(df["order_value"])
    df["freight_share"] = (df["freight_value"] / df["order_value"].replace(0, np.nan)).fillna(0)
    df["multi_seller"] = (df["seller_count"] > 1).astype(int)
    df["multi_item"] = (df["item_count"] > 1).astype(int)
    df["purchase_ym"] = df["purchase_timestamp"].dt.strftime("%Y-%m")
    df["payment_type_main"] = df["payment_type_main"].fillna("unknown")
    # Fixed-effect levels with very few orders (the 2016 start-up months, one order with no payment record) make
    # the logistic regression numerically unstable (quasi-separation -> undefined robust SEs), so levels with
    # fewer than MIN_LEVEL_N orders are pooled.  The pooling is reported with the results.
    for src, dst, other in [("purchase_ym", "month_fe", "sparse_months"), ("payment_type_main", "payment_fe", "other")]:
        counts = df[src].map(df[src].value_counts())
        df[dst] = df[src].where(counts >= MIN_LEVEL_N, other)
    return df


MIN_LEVEL_N = 200


def fmt_p(p: float) -> str:
    """p-values below double precision print as 0.0 - report them as a bound instead of 'p = 0'."""
    if p == 0.0:
        return "p < 1e-300 (below double precision)"
    if p < 0.001:
        return f"p = {p:.2e}"
    return f"p = {p:.4f}"


def rank_biserial(u: float, n1: int, n2: int) -> float:
    """r = 2U/(n1 n2) - 1 where U is the statistic of group 1 (positive => group 1 ranks higher)."""
    return 2 * u / (n1 * n2) - 1


def cliffs_delta(a: np.ndarray, b: np.ndarray) -> float:
    """P(a > b) - P(a < b), computed exactly via value counts (scores take 5 values)."""
    va = pd.Series(a).value_counts()
    vb = pd.Series(b).value_counts()
    gt = lt = 0.0
    for x, cx in va.items():
        gt += cx * vb[vb.index < x].sum()
        lt += cx * vb[vb.index > x].sum()
    return (gt - lt) / (len(a) * len(b))


def bootstrap_ci(a, b, fn, n_boot=2000, seed=RANDOM_SEED):
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        vals.append(fn(rng.choice(a, len(a)), rng.choice(b, len(b))))
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def run_stats() -> dict:
    df = analysis_frame()
    on = df.loc[df["late"] == 0, "review_score"].to_numpy()
    late = df.loc[df["late"] == 1, "review_score"].to_numpy()
    r: dict = {"research_question": "Is late delivery associated with lower customer review scores?",
               "H0": "The distribution of review scores is the same for late and on-time delivered orders.",
               "H1": "Review scores of late orders are distributed differently (two-sided) from on-time orders.",
               "alpha": 0.05, "unit": "delivered order with a review (latest review per order)",
               "n_total": int(len(df)), "n_on_time": int(len(on)), "n_late": int(len(late))}

    # --------------------------------------------------------------- descriptives
    desc = df.groupby("late")["review_score"].agg(["count", "mean", "median", "std"]).rename(index={0: "on_time", 1: "late"})
    r["descriptives"] = desc.round(4).to_dict(orient="index")

    # --------------------------------------------------------------- assumption checks
    rng = np.random.default_rng(RANDOM_SEED)
    sh_on = stats.shapiro(rng.choice(on, min(5000, len(on)), replace=False))
    sh_late = stats.shapiro(rng.choice(late, min(5000, len(late)), replace=False))
    lev = stats.levene(on, late, center="median")
    r["assumptions"] = {
        "variable_type": "review_score is ordinal (1-5); late is binary",
        "normality_shapiro_sample5000": {"on_time_W": round(sh_on.statistic, 4), "on_time_p": float(sh_on.pvalue),
                                         "late_W": round(sh_late.statistic, 4), "late_p": float(sh_late.pvalue)},
        "skewness": {"on_time": round(float(stats.skew(on)), 4), "late": round(float(stats.skew(late)), 4)},
        "levene_brown_forsythe": {"W": round(float(lev.statistic), 4), "p": float(lev.pvalue)},
        "independence": "one row per order; latest review kept when an order had several reviews",
        "repeat_customers_share": round(float(df["customer_unique_id"].duplicated(keep=False).mean()), 4),
        "conclusion": ("Normality is rejected and variances differ, and the outcome is ordinal - so the "
                       "non-parametric Mann-Whitney U test is the primary test; Welch's t-test is reported only "
                       "as a large-sample robustness check on the mean difference."),
    }

    # --------------------------------------------------------------- primary: Mann-Whitney U
    mw = stats.mannwhitneyu(late, on, alternative="two-sided")
    rb = rank_biserial(mw.statistic, len(late), len(on))
    cd = cliffs_delta(late, on)
    rb_ci = bootstrap_ci(late, on, lambda a, b: cliffs_delta(a, b), n_boot=500)
    r["mann_whitney"] = {"U": float(mw.statistic), "p_value": float(mw.pvalue), "p_value_text": fmt_p(mw.pvalue),
                         "rank_biserial_r": round(float(rb), 4), "cliffs_delta": round(float(cd), 4),
                         "cliffs_delta_95ci_bootstrap": [round(v, 4) for v in rb_ci],
                         "interpretation_scale": "|delta| <0.147 negligible, <0.33 small, <0.474 medium, else large (Romano et al.)"}

    # --------------------------------------------------------------- robustness: Welch t on means
    wt = stats.ttest_ind(late, on, equal_var=False)
    diff = late.mean() - on.mean()
    se = np.sqrt(late.var(ddof=1) / len(late) + on.var(ddof=1) / len(on))
    dof = se ** 4 / ((late.var(ddof=1) / len(late)) ** 2 / (len(late) - 1) + (on.var(ddof=1) / len(on)) ** 2 / (len(on) - 1))
    tcrit = stats.t.ppf(0.975, dof)
    pooled_sd = np.sqrt(((len(late) - 1) * late.var(ddof=1) + (len(on) - 1) * on.var(ddof=1)) / (len(late) + len(on) - 2))
    r["welch_t"] = {"t": round(float(wt.statistic), 4), "p_value": float(wt.pvalue), "df": round(float(dof), 1),
                    "mean_difference_late_minus_on_time": round(float(diff), 4),
                    "mean_difference_95ci": [round(float(diff - tcrit * se), 4), round(float(diff + tcrit * se), 4)],
                    "cohens_d": round(float(diff / pooled_sd), 4)}

    # --------------------------------------------------------------- secondary: chi-square on negative reviews
    ct = pd.crosstab(df["late"], df["negative"])
    chi2, p_chi, dof_c, expected = stats.chi2_contingency(ct, correction=False)
    n = ct.values.sum()
    phi = np.sqrt(chi2 / n)
    a, b = ct.loc[1, 1], ct.loc[1, 0]   # late: negative, not negative
    c, d = ct.loc[0, 1], ct.loc[0, 0]   # on time
    p1, p0 = a / (a + b), c / (c + d)
    rr = p1 / p0
    se_log_rr = np.sqrt(1 / a - 1 / (a + b) + 1 / c - 1 / (c + d))
    rd = p1 - p0
    se_rd = np.sqrt(p1 * (1 - p1) / (a + b) + p0 * (1 - p0) / (c + d))
    odds = (a * d) / (b * c)
    se_log_or = np.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    r["chi_square"] = {"contingency": {"late_negative": int(a), "late_not_negative": int(b),
                                   "on_time_negative": int(c), "on_time_not_negative": int(d)}, "chi2": round(float(chi2), 2), "dof": int(dof_c),
                       "p_value": float(p_chi), "min_expected_count": round(float(expected.min()), 1),
                       "phi_cramers_v": round(float(phi), 4),
                       "negative_rate_late": round(float(p1), 4), "negative_rate_on_time": round(float(p0), 4),
                       "risk_ratio": round(float(rr), 3),
                       "risk_ratio_95ci": [round(float(np.exp(np.log(rr) - 1.96 * se_log_rr)), 3),
                                           round(float(np.exp(np.log(rr) + 1.96 * se_log_rr)), 3)],
                       "risk_difference": round(float(rd), 4),
                       "risk_difference_95ci": [round(float(rd - 1.96 * se_rd), 4), round(float(rd + 1.96 * se_rd), 4)],
                       "odds_ratio": round(float(odds), 3),
                       "odds_ratio_95ci": [round(float(np.exp(np.log(odds) - 1.96 * se_log_or)), 3),
                                           round(float(np.exp(np.log(odds) + 1.96 * se_log_or)), 3)]}

    # --------------------------------------------------------------- dose-response
    late_df = df[df["late"] == 1]
    sp = stats.spearmanr(late_df["delay_days"].astype(float), late_df["review_score"])
    sp_all = stats.spearmanr(df["delay_days"].astype(float), df["review_score"])
    r["dose_response"] = {"spearman_delay_vs_score_late_orders": {"rho": round(float(sp.statistic), 4), "p_value": float(sp.pvalue),
                                                                  "n": int(len(late_df))},
                          "spearman_delay_vs_score_all_delivered": {"rho": round(float(sp_all.statistic), 4),
                                                                    "p_value": float(sp_all.pvalue)}}

    # --------------------------------------------------------------- confounder-adjusted logistic regression
    formula = ("negative ~ late + log_order_value + freight_share + multi_item + multi_seller + "
               "C(customer_region) + C(payment_fe) + C(month_fe, Treatment(reference='2018-01'))")
    model = smf.glm(formula, data=df, family=sm.families.Binomial()).fit(cov_type="HC1")
    coef = model.params["late"]
    ci = model.conf_int().loc["late"]
    r["logistic_regression"] = {
        "formula": formula, "n": int(model.nobs),
        "adjusted_odds_ratio_late": round(float(np.exp(coef)), 3),
        "adjusted_or_95ci": [round(float(np.exp(ci[0])), 3), round(float(np.exp(ci[1])), 3)],
        "p_value_late": float(model.pvalues["late"]),
        "pseudo_r2_mcfadden": round(float(1 - model.llf / model.llnull), 4),
        "note": "Robust (HC1) standard errors; month fixed effects absorb seasonality and growth.",
        "pooled_levels": {"min_orders_per_level": MIN_LEVEL_N,
                          "months_pooled": sorted(df.loc[df["month_fe"] == "sparse_months", "purchase_ym"].unique().tolist()),
                          "orders_in_pooled_months": int((df["month_fe"] == "sparse_months").sum()),
                          "payment_types_pooled": sorted(df.loc[df["payment_fe"] == "other", "payment_type_main"].unique().tolist())},
        "ci_finite": bool(np.isfinite(ci).all())}
    (OUT / "logistic_regression_summary.txt").write_text(str(model.summary()), encoding="utf-8")

    # Ordinal robustness: ordered logit on the full 1-5 scale
    try:
        from statsmodels.miscmodels.ordinal_model import OrderedModel
        X = pd.get_dummies(df[["late", "log_order_value", "freight_share", "multi_item", "multi_seller",
                               "customer_region"]], columns=["customer_region"], drop_first=True, dtype=float)
        om = OrderedModel(df["review_score"], X, distr="logit").fit(method="bfgs", disp=False, maxiter=500)
        r["ordered_logit"] = {"coef_late": round(float(om.params["late"]), 4),
                              "odds_ratio_higher_score_if_late": round(float(np.exp(om.params["late"])), 4),
                              "p_value_late": float(om.pvalues["late"])}
    except Exception as exc:  # documented, not hidden
        r["ordered_logit"] = {"error": repr(exc)}

    # --------------------------------------------------------------- decision
    r["decision"] = ("Reject H0" if mw.pvalue < r["alpha"] else "Fail to reject H0")
    r["interpretation"] = (
        f"Late orders have a mean review score of {late.mean():.2f} vs {on.mean():.2f} for on-time orders "
        f"(difference {diff:.2f} points, 95% CI {r['welch_t']['mean_difference_95ci']}). "
        f"Mann-Whitney U {fmt_p(mw.pvalue)}; Cliff's delta={cd:.3f}. "
        f"{p1:.1%} of late orders receive a 1-2 star review vs {p0:.1%} of on-time orders "
        f"(risk ratio {rr:.2f}). After adjusting for order value, freight share, basket complexity, region, "
        f"payment type and month the adjusted odds ratio is {np.exp(coef):.2f} (95% CI {np.exp(ci[0]):.2f}-{np.exp(ci[1]):.2f}), "
        + ("- the confidence interval could not be computed. " if not np.isfinite(ci).all() else
           "so the association persists. " if (np.exp(ci[0]) > 1 or np.exp(ci[1]) < 1) else
           "which includes 1 (no adjusted association). ")
        + "This is an observational association, not proof of causation.")

    # --------------------------------------------------------------- figures
    PLOTS.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7, 3.4))
    means = [on.mean(), late.mean()]
    cis = [stats.t.interval(0.95, len(x) - 1, loc=x.mean(), scale=stats.sem(x)) for x in (on, late)]
    ax.bar(["On time", "Late"], means, color=[SERIES[0], STATUS["critical"]], width=0.5,
           yerr=[[m - c[0] for m, c in zip(means, cis)], [c[1] - m for m, c in zip(means, cis)]],
           capsize=6, ecolor=INK_2)
    for i, m in enumerate(means):
        ax.text(i, m + 0.12, f"{m:.2f}", ha="center", color=INK_2)
    ax.set_ylim(0, 5.2)
    ax.set_ylabel("mean review score (95% CI)")
    ptxt = "p<0.001" if mw.pvalue < 0.001 else f"p={mw.pvalue:.3f}"  # chart title only; exact value in the JSON
    ax.set_title(f"Mean review score: late vs on time (n={len(df):,}, Mann-Whitney {ptxt})")
    save(fig, PLOTS / "mean_review_late_vs_ontime.png")

    fig, ax = plt.subplots(figsize=(7, 3.4))
    ax.bar(["On time", "Late"], [p0, p1], color=[SERIES[0], STATUS["critical"]], width=0.5)
    for i, v in enumerate([p0, p1]):
        ax.text(i, v + 0.01, f"{v:.1%}", ha="center", color=INK_2)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.set_title(f"Share of 1-2 star reviews (risk ratio {rr:.2f})")
    save(fig, PLOTS / "negative_review_share.png")

    write_json(r, OUT / "statistical_results.json")
    log.info("Stats: %s", r["interpretation"])
    return r
