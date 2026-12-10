"""Stage 4A - Exploratory data analysis on the Gold star schema.

Every figure and number here is computed from data/gold; outputs go to
artifacts/plots/eda and reports/business_insights.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import ARTIFACTS_DIR, GOLD_DIR, REGIONS, REPORTS_DIR
from .utils import df_to_markdown, get_logger, read_delta, write_json
from .viz import BRL_FMT, INK_2, PCT_FMT, SEQ_BLUE, SERIES, STATUS, plt, save

log = get_logger("eda")
PLOTS = ARTIFACTS_DIR / "plots" / "eda"


def load_gold() -> dict[str, pd.DataFrame]:
    names = ["dim_date", "dim_customer", "dim_seller", "dim_product", "fact_orders", "fact_order_items"]
    return {n: read_delta(GOLD_DIR / n) for n in names}


def build_views(g: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    fo = g["fact_orders"].merge(g["dim_customer"][["customer_key", "customer_unique_id", "customer_state",
                                                   "customer_region"]], on="customer_key", how="left")
    fo["purchase_month"] = fo["purchase_timestamp"].dt.to_period("M").dt.to_timestamp()
    fi = (g["fact_order_items"]
          .merge(g["dim_product"][["product_key", "product_category"]], on="product_key", how="left")
          .merge(g["dim_seller"][["seller_key", "seller_id", "seller_state", "seller_region"]], on="seller_key", how="left")
          .merge(g["dim_customer"][["customer_key", "customer_region", "customer_state"]], on="customer_key", how="left"))
    fi = fi.merge(fo[["order_id", "purchase_timestamp", "purchase_month"]], on="order_id", how="left")
    return fo, fi


def run_eda() -> dict:
    g = load_gold()
    fo, fi = build_views(g)
    rev_items = fi[fi["is_revenue_order"]]
    rev_orders = fo[fo["is_revenue_order"]]
    delivered = fo[fo["is_delivered"]]
    s: dict = {}

    # ---------------------------------------------------------------- headline KPIs
    s["kpis"] = {
        "orders_total": int(len(fo)), "orders_revenue": int(len(rev_orders)),
        "gmv_price_brl": round(float(rev_items["price"].sum()), 2),
        "freight_brl": round(float(rev_items["freight_value"].sum()), 2),
        "gross_revenue_incl_freight_brl": round(float(rev_items["item_total"].sum()), 2),
        "payments_brl": round(float(rev_orders["payment_value"].sum()), 2),
        "unique_customers": int(rev_orders["customer_unique_id"].nunique()),
        "active_sellers": int(rev_items["seller_key"].nunique()),
        "aov_brl": round(float(rev_items["item_total"].sum() / rev_orders["order_id"].nunique()), 2),
        "avg_review_score": round(float(fo["review_score"].dropna().astype(float).mean()), 3),
        "delivered_orders": int(len(delivered)),
        "late_rate": round(float(delivered["is_late"].mean()), 4),
        "median_delivery_days": round(float(delivered["delivery_days"].median()), 2),
        "mean_delivery_days": round(float(delivered["delivery_days"].mean()), 2),
        "mean_estimated_days": round(float(delivered["estimated_delivery_days"].mean()), 2),
        "period_start": str(fo["purchase_timestamp"].min()), "period_end": str(fo["purchase_timestamp"].max()),
    }

    # ---------------------------------------------------------------- 1. monthly trend
    monthly = (rev_items.groupby("purchase_month").agg(revenue=("item_total", "sum"), orders=("order_id", "nunique"))
               .reset_index())
    late_m = delivered.groupby("purchase_month").agg(late_rate=("is_late", "mean"), delivered=("order_id", "size")).reset_index()
    monthly = monthly.merge(late_m, on="purchase_month", how="left")
    monthly.to_csv(REPORTS_DIR / "business_insights" / "eda_monthly.csv", index=False)
    full = monthly[(monthly["purchase_month"] >= "2017-01-01") & (monthly["purchase_month"] <= "2018-08-01")]
    s["revenue_2017"] = round(float(monthly.loc[monthly["purchase_month"].dt.year == 2017, "revenue"].sum()), 2)
    jan_aug = lambda y: monthly[(monthly["purchase_month"].dt.year == y) & (monthly["purchase_month"].dt.month <= 8)]["revenue"].sum()
    s["revenue_jan_aug_2017"] = round(float(jan_aug(2017)), 2)
    s["revenue_jan_aug_2018"] = round(float(jan_aug(2018)), 2)
    s["yoy_growth_jan_aug"] = round(float(jan_aug(2018) / jan_aug(2017) - 1), 4)
    peak = full.loc[full["revenue"].idxmax()]
    s["peak_month"] = {"month": str(peak["purchase_month"].date()), "revenue": round(float(peak["revenue"]), 2)}

    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(full["purchase_month"], full["revenue"], color=SERIES[0], marker="o", markersize=4)
    ax.yaxis.set_major_formatter(BRL_FMT)
    ax.set_title("Monthly revenue (items + freight), Jan 2017 - Aug 2018")
    ax.annotate(f"{pd.Timestamp(peak['purchase_month']):%b %Y} peak\n{BRL_FMT(peak['revenue'])}", (peak["purchase_month"], peak["revenue"]),
                xytext=(-10, 0), textcoords="offset points", color=INK_2, fontsize=9, ha="right", va="center",
                bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="none"))
    ax.set_ylim(0)
    save(fig, PLOTS / "01_monthly_revenue.png")

    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(full["purchase_month"], full["late_rate"], color=STATUS["critical"], marker="o", markersize=4)
    ax.yaxis.set_major_formatter(PCT_FMT)
    ax.set_ylim(0)
    ax.set_title("Late-delivery rate by purchase month (delivered orders)")
    save(fig, PLOTS / "02_monthly_late_rate.png")

    # ---------------------------------------------------------------- 2. order patterns
    fo["weekday"] = fo["purchase_timestamp"].dt.dayofweek
    fo["hour"] = fo["purchase_timestamp"].dt.hour
    heat = fo.pivot_table(index="weekday", columns="hour", values="order_id", aggfunc="count").fillna(0)
    fig, ax = plt.subplots(figsize=(9, 3.2))
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seqblue", ["#ffffff"] + SEQ_BLUE)
    im = ax.imshow(heat.values, aspect="auto", cmap=cmap)
    ax.set_yticks(range(7), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    ax.set_xticks(range(0, 24, 2), [f"{h:02d}h" for h in range(0, 24, 2)])
    ax.grid(False)
    ax.set_title("Orders by weekday and hour of purchase")
    fig.colorbar(im, ax=ax, label="orders", shrink=0.8)
    save(fig, PLOTS / "03_orders_weekday_hour.png")
    s["busiest_weekday"] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][int(heat.sum(axis=1).idxmax())]
    s["weekend_share_orders"] = round(float((fo["weekday"] >= 5).mean()), 4)

    # ---------------------------------------------------------------- 3. delivery performance
    fig, ax = plt.subplots(figsize=(9, 3.6))
    dd = delivered["delivery_days"].clip(upper=60)
    ax.hist(dd, bins=60, color=SERIES[0], rwidth=0.9)
    ax.axvline(delivered["delivery_days"].median(), color=INK_2, linestyle="--", linewidth=1)
    ax.text(delivered["delivery_days"].median() + 0.5, ax.get_ylim()[1] * 0.9,
            f"median {delivered['delivery_days'].median():.1f} days", color=INK_2, fontsize=9)
    ax.set_xlabel("days from purchase to delivery (capped at 60)")
    ax.set_ylabel("orders")
    ax.set_title("Delivery time distribution")
    save(fig, PLOTS / "04_delivery_days_hist.png")

    reg = (delivered.groupby("customer_region")
           .agg(orders=("order_id", "size"), late_rate=("is_late", "mean"),
                avg_delivery_days=("delivery_days", "mean"), avg_review=("review_score", lambda x: x.dropna().astype(float).mean()))
           .reindex(REGIONS).reset_index())
    reg_rev = rev_items.groupby("customer_region")["item_total"].sum()
    reg["revenue"] = reg["customer_region"].map(reg_rev)
    reg.to_csv(REPORTS_DIR / "business_insights" / "eda_region.csv", index=False)
    s["region"] = reg.round(4).to_dict(orient="records")

    st = (delivered.groupby("customer_state")
          .agg(orders=("order_id", "size"), late_rate=("is_late", "mean"), avg_delivery_days=("delivery_days", "mean"))
          .reset_index().sort_values("late_rate", ascending=True))
    st.to_csv(REPORTS_DIR / "business_insights" / "eda_state.csv", index=False)
    fig, ax = plt.subplots(figsize=(8, 6.5))
    colors = [STATUS["critical"] if v > delivered["is_late"].mean() else SERIES[0] for v in st["late_rate"]]
    ax.barh(st["customer_state"], st["late_rate"], color=colors, height=0.7)
    ax.axvline(delivered["is_late"].mean(), color=INK_2, linestyle="--", linewidth=1)
    ax.text(delivered["is_late"].mean(), -1.3, f" national {delivered['is_late'].mean():.1%}", color=INK_2, fontsize=9)
    ax.xaxis.set_major_formatter(PCT_FMT)
    ax.set_title("Late-delivery rate by customer state (red = above national rate)")
    save(fig, PLOTS / "05_late_rate_by_state.png")
    s["worst_states_late_rate"] = st.sort_values("late_rate", ascending=False).head(5).round(4).to_dict(orient="records")

    # ---------------------------------------------------------------- 4. reviews vs delivery
    rv = delivered[delivered["has_review"]].copy()
    rv["review_score"] = rv["review_score"].astype(int)
    dist = pd.crosstab(rv["is_late"], rv["review_score"], normalize="index")
    fig, ax = plt.subplots(figsize=(9, 3.4))
    w = 0.38
    x = np.arange(1, 6)
    ax.bar(x - w / 2 - 0.01, dist.loc[False], width=w, color=SERIES[0], label="On time")
    ax.bar(x + w / 2 + 0.01, dist.loc[True], width=w, color=STATUS["critical"], label="Late")
    ax.set_xticks(x, [f"{i}★" for i in x])
    ax.yaxis.set_major_formatter(PCT_FMT)
    ax.legend(loc="upper left")
    ax.set_title("Review-score distribution: late vs on-time orders")
    save(fig, PLOTS / "06_review_dist_late_vs_ontime.png")
    s["review_share_by_late"] = {str(k): {int(c): round(float(v), 4) for c, v in row.items()} for k, row in dist.iterrows()}

    # ---------------------------------------------------------------- 5. customers
    cust_orders = rev_orders.groupby("customer_unique_id")["order_id"].nunique()
    s["repeat_customer_rate"] = round(float((cust_orders > 1).mean()), 4)
    s["orders_per_customer"] = round(float(cust_orders.mean()), 4)
    pay = rev_orders["payment_type_main"].value_counts(normalize=True).round(4)
    s["payment_mix"] = pay.to_dict()
    s["avg_installments_credit_card"] = round(float(rev_orders.loc[rev_orders["payment_type_main"] == "credit_card",
                                                                  "payment_installments_max"].mean()), 2)

    # ---------------------------------------------------------------- 6. sellers
    seller = (rev_items.groupby("seller_id").agg(revenue=("item_total", "sum"), orders=("order_id", "nunique"))
              .sort_values("revenue", ascending=False))
    cum = seller["revenue"].cumsum() / seller["revenue"].sum()
    s["sellers_for_80pct_revenue"] = int((cum <= 0.8).sum() + 1)
    s["sellers_total"] = int(len(seller))
    s["top10pct_sellers_revenue_share"] = round(float(seller["revenue"].head(int(len(seller) * 0.1)).sum() / seller["revenue"].sum()), 4)
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.plot(np.arange(1, len(cum) + 1) / len(cum), cum.values, color=SERIES[0])
    ax.axhline(0.8, color=INK_2, linestyle="--", linewidth=1)
    ax.xaxis.set_major_formatter(PCT_FMT)
    ax.yaxis.set_major_formatter(PCT_FMT)
    ax.set_xlabel("share of sellers (ranked by revenue)")
    ax.set_ylabel("cumulative share of revenue")
    ax.set_title(f"Seller concentration: {s['sellers_for_80pct_revenue']:,} of {len(seller):,} sellers make 80% of revenue")
    save(fig, PLOTS / "07_seller_pareto.png")

    so = fi[fi["is_delivered"]].drop_duplicates(["order_id", "seller_id"])
    seller_perf = so.groupby("seller_id").agg(orders=("order_id", "nunique"), late_rate=("is_late", "mean"),
                                              avg_review=("review_score", lambda x: x.dropna().astype(float).mean()))
    active = seller_perf[seller_perf["orders"] >= 30]
    s["sellers_30plus_orders"] = int(len(active))
    s["sellers_30plus_late_rate_gt_20pct"] = int((active["late_rate"] > 0.20).sum())
    s["corr_seller_late_rate_vs_avg_review"] = round(float(active["late_rate"].corr(active["avg_review"], method="spearman")), 4)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.scatter(active["late_rate"], active["avg_review"], s=np.clip(active["orders"] / 8, 8, 120),
               color=SERIES[0], alpha=0.55, edgecolor="white", linewidth=0.6)
    ax.xaxis.set_major_formatter(PCT_FMT)
    ax.set_xlabel("seller late-delivery rate")
    ax.set_ylabel("seller average review score")
    ax.set_title("Sellers with ≥30 delivered orders: lateness vs rating (size = orders)")
    save(fig, PLOTS / "08_seller_late_vs_review.png")
    seller_perf.reset_index().to_csv(REPORTS_DIR / "business_insights" / "eda_seller_performance.csv", index=False)

    # ---------------------------------------------------------------- 7. categories
    cat = (rev_items.groupby("product_category").agg(revenue=("item_total", "sum"), items=("order_item_id", "size"))
           .sort_values("revenue", ascending=False))
    cat_rev = fi[fi["is_delivered"]].drop_duplicates(["order_id", "product_category"]).groupby("product_category").agg(
        late_rate=("is_late", "mean"), avg_review=("review_score", lambda x: x.dropna().astype(float).mean()))
    cat = cat.join(cat_rev)
    cat.reset_index().to_csv(REPORTS_DIR / "business_insights" / "eda_category.csv", index=False)
    top = cat.head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ax.barh(top.index, top["revenue"], color=SERIES[0], height=0.7)
    ax.xaxis.set_major_formatter(BRL_FMT)
    ax.set_title("Top 12 product categories by revenue")
    save(fig, PLOTS / "09_top_categories.png")
    s["top_categories"] = cat.head(5).round(4).reset_index().to_dict(orient="records")
    s["top5_category_revenue_share"] = round(float(cat["revenue"].head(5).sum() / cat["revenue"].sum()), 4)

    # ---------------------------------------------------------------- 8. review score overall
    sc = fo["review_score"].dropna().astype(int).value_counts(normalize=True).sort_index()
    s["review_score_share"] = {int(k): round(float(v), 4) for k, v in sc.items()}
    fig, ax = plt.subplots(figsize=(6, 3.2))
    ax.bar([f"{i}★" for i in sc.index], sc.values, color=SERIES[0], width=0.6)
    ax.yaxis.set_major_formatter(PCT_FMT)
    ax.set_title("Review-score distribution (all reviewed orders)")
    save(fig, PLOTS / "10_review_distribution.png")

    # ---------------------------------------------------------------- 9. delay buckets vs review
    rv["delay_bucket"] = pd.cut(rv["delay_days"].astype(float), bins=[-1000, -8, -1, 0, 3, 7, 14, 1000],
                                labels=["8+ days early", "1-7 days early", "on the day", "1-3 late",
                                        "4-7 late", "8-14 late", "15+ late"])
    bucket = rv.groupby("delay_bucket", observed=True).agg(orders=("order_id", "size"),
                                                           avg_review=("review_score", "mean"),
                                                           negative_share=("is_negative_review", "mean")).reset_index()
    bucket.to_csv(REPORTS_DIR / "business_insights" / "eda_delay_buckets.csv", index=False)
    s["delay_buckets"] = bucket.round(4).astype({"delay_bucket": str}).to_dict(orient="records")
    fig, ax = plt.subplots(figsize=(9, 3.4))
    cols = [SERIES[0]] * 3 + [STATUS["critical"]] * 4
    ax.bar(bucket["delay_bucket"].astype(str), bucket["avg_review"], color=cols, width=0.65)
    for xi, (v, n) in enumerate(zip(bucket["avg_review"], bucket["orders"])):
        ax.text(xi, v + 0.05, f"{v:.2f}", ha="center", color=INK_2, fontsize=9)
    ax.set_ylim(0, 5.3)
    ax.set_ylabel("average review score")
    ax.set_title("Average review score by delivery outcome vs the promised date")
    save(fig, PLOTS / "11_review_by_delay_bucket.png")

    write_json(s, REPORTS_DIR / "business_insights" / "eda_summary.json")
    md = ["# EDA summary (computed from Gold)", "", "## Headline KPIs", "",
          df_to_markdown(pd.DataFrame([s["kpis"]]).T.reset_index().rename(columns={"index": "kpi", 0: "value"})), "",
          "## Region view (delivered orders)", "", df_to_markdown(reg, floatfmt=",.4f"), "",
          "## Review score by delay bucket", "", df_to_markdown(bucket.astype({"delay_bucket": str}), floatfmt=",.4f"), "",
          "## Top categories", "", df_to_markdown(cat.head(10).reset_index(), floatfmt=",.3f"), "",
          f"- Repeat-customer rate: {s['repeat_customer_rate']:.2%}",
          f"- Sellers generating 80% of revenue: {s['sellers_for_80pct_revenue']:,} of {s['sellers_total']:,}",
          f"- Jan-Aug revenue growth 2018 vs 2017: {s['yoy_growth_jan_aug']:.1%}",
          f"- Spearman(seller late rate, seller avg review), sellers with >=30 orders: {s['corr_seller_late_rate_vs_avg_review']}"]
    (REPORTS_DIR / "business_insights" / "eda_summary.md").write_text("\n".join(md), encoding="utf-8")
    log.info("EDA complete")
    return s
