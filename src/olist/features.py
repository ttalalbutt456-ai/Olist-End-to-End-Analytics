"""Track 5 - Feature engineering for late-delivery prediction.

Prediction moment: the order has just been APPROVED (payment confirmed) and is handed to the
seller.  Every feature must be knowable at that moment.  Anything recorded later (carrier
hand-over, customer delivery, reviews, final status) is excluded - see LEAKAGE_AUDIT.

Historical rates (seller / lane / customer-state) are computed point-in-time: an order only
"sees" past orders whose DELIVERY had already happened before its own purchase timestamp,
because that is the only time the past order's lateness was actually known.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .cleaning import load_silver
from .config import ML_DIR, STATE_TO_REGION
from .gold import haversine_km
from .utils import get_logger

log = get_logger("features")

TARGET = "is_late"

# ---------------------------------------------------------------------------------------
# Leakage audit - every source column that is NOT allowed as a predictor, and why.
# ---------------------------------------------------------------------------------------
LEAKAGE_AUDIT = [
    ("order_delivered_customer_date", "Actual delivery timestamp - it defines the target itself.", "removed"),
    ("delivery_days / delay_days", "Derived from the actual delivery date (target leakage).", "removed"),
    ("order_delivered_carrier_date", "Carrier hand-over happens days after approval; unknown at prediction time.", "removed"),
    ("carrier_handover_days", "Derived from carrier hand-over date (future information).", "removed"),
    ("order_status", "Final status ('delivered', 'canceled') is only known at the end of the order lifecycle.", "removed"),
    ("review_score / review_comment_* / review dates", "Written after delivery; also reflects lateness (reverse causality).", "removed"),
    ("payment_value (sum)", "Known at checkout but redundant with order_value (price+freight); dropped to avoid duplication.", "removed (redundant)"),
    ("seller / lane historical late rate computed on the full dataset", "Would include future orders' outcomes (temporal leakage).",
     "replaced by point-in-time version using only deliveries completed before the order's purchase"),
    ("random train/test split", "Would let the model learn from orders placed after the test orders.",
     "replaced by a chronological split (train < valid < test)"),
    ("customer_unique_id / order_id / seller_id as raw IDs", "High-cardinality identifiers -> memorisation, not generalisation.", "removed"),
    ("past orders' delivery / hand-over times", "Outcomes of OTHER orders are legitimate history only once those orders "
     "have finished.", "used only through point-in-time aggregates (lane mean delivery days, seller mean hand-over days, "
     "platform late rate of the last 14 days) over orders delivered strictly before the purchase timestamp"),
    ("shipping_limit_date", "Seller hand-over deadline set by the platform when the order is confirmed; ASSUMED known at "
     "approval (Olist documents it as the seller's deadline, not an observed event).", "kept as handling_window_days (assumption)"),
    ("labels of training orders purchased just before a validation window or the test period",
     "Their delivery outcome is only observed a few weeks later, inside the next window; no FEATURE uses an outcome "
     "before it is observed, but the training LABEL of those last orders would not yet be known in production. A "
     "production retrain needs a label-maturity gap (train only on orders whose promised date has passed).",
     "accepted and disclosed (affects only the last ~3-4 weeks before each cut-off)"),
]
FORBIDDEN_FEATURES = {"order_delivered_customer_date", "order_delivered_carrier_date", "delivery_days", "delay_days",
                      "carrier_handover_days", "order_status", "review_score", "has_review", "has_comment",
                      "is_negative_review", "is_delivered", "delivered_date_key", "payment_value", "order_id",
                      "customer_id", "customer_unique_id", "seller_id"}

NUMERIC_FEATURES = [
    "estimated_delivery_days", "approval_hours", "handling_window_days", "item_count", "seller_count",
    "product_count", "items_value", "freight_value", "freight_share", "order_value", "payment_installments_max",
    "payment_methods", "total_weight_g", "max_weight_g", "total_volume_cm3", "max_length_cm", "photos_qty_mean",
    "distance_km", "customer_lat", "customer_lng", "seller_lat", "seller_lng", "same_state",
    "purchase_month", "purchase_dow", "purchase_hour", "is_weekend",
    "seller_prior_deliveries", "seller_prior_late_rate", "lane_prior_deliveries", "lane_prior_late_rate",
    "cstate_prior_late_rate", "orders_last_7d", "seller_orders_last_30d",
    "lane_prior_mean_delivery_days", "promise_margin_days", "seller_prior_mean_handover_days",
    "platform_late_rate_14d", "platform_deliveries_14d",
]
CATEGORICAL_FEATURES = ["customer_region", "customer_state", "seller_state", "main_category", "payment_type_main"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES


def _point_in_time_rate(orders: pd.DataFrame, group_col: str, prior_strength: float, prior_rate: float,
                        prefix: str) -> pd.DataFrame:
    """For each order: deliveries (count, late count) in the same group completed strictly before purchase."""
    ev = orders.loc[orders["delivered_ts"].notna(), [group_col, "delivered_ts", "is_late"]].copy()
    ev = ev.sort_values("delivered_ts")
    ev["cum_n"] = ev.groupby(group_col).cumcount() + 1
    ev["cum_late"] = ev.groupby(group_col)["is_late"].cumsum()
    q = orders[["order_id", group_col, "purchase_ts"]].sort_values("purchase_ts")
    m = pd.merge_asof(q, ev[[group_col, "delivered_ts", "cum_n", "cum_late"]].rename(columns={"delivered_ts": "ts"}),
                      left_on="purchase_ts", right_on="ts", by=group_col, direction="backward",
                      allow_exact_matches=False)
    m["cum_n"] = m["cum_n"].fillna(0)
    m["cum_late"] = m["cum_late"].fillna(0)
    m[f"{prefix}_prior_deliveries"] = m["cum_n"]
    # Bayesian smoothing toward a prior rate so that sellers with few past orders are not extreme
    m[f"{prefix}_prior_late_rate"] = (m["cum_late"] + prior_strength * prior_rate) / (m["cum_n"] + prior_strength)
    return m[["order_id", f"{prefix}_prior_deliveries", f"{prefix}_prior_late_rate"]]


def _point_in_time_mean(orders: pd.DataFrame, group_col: str, value_col: str, prior_strength: float,
                        prior_mean: float, name: str) -> pd.DataFrame:
    """Smoothed mean of `value_col` over the group's past orders whose delivery completed strictly before purchase.
    `value_col` may describe the PAST orders' own outcomes (e.g. their delivery time): it is only aggregated over
    orders already finished at the prediction moment, never read for the order being predicted."""
    ev = orders.loc[orders["delivered_ts"].notna() & orders[value_col].notna(),
                    [group_col, "delivered_ts", value_col]].sort_values("delivered_ts")
    ev["cum_n"] = ev.groupby(group_col).cumcount() + 1
    ev["cum_sum"] = ev.groupby(group_col)[value_col].cumsum()
    q = orders[["order_id", group_col, "purchase_ts"]].sort_values("purchase_ts")
    m = pd.merge_asof(q, ev[[group_col, "delivered_ts", "cum_n", "cum_sum"]].rename(columns={"delivered_ts": "ts"}),
                      left_on="purchase_ts", right_on="ts", by=group_col, direction="backward",
                      allow_exact_matches=False)
    n, s = m["cum_n"].fillna(0), m["cum_sum"].fillna(0)
    m[name] = (s + prior_strength * prior_mean) / (n + prior_strength)
    return m[["order_id", name]]


def _recent_platform_late_rate(orders: pd.DataFrame, window_days: int, prior_strength: float,
                               prior_rate: float) -> tuple[pd.Series, pd.Series]:
    """Platform-wide share of deliveries completed in (purchase - window, purchase) that were late - a congestion
    signal the platform can see at prediction time (it only uses deliveries that have already happened)."""
    ev = orders.loc[orders["delivered_ts"].notna(), ["delivered_ts", TARGET]].sort_values("delivered_ts")
    t = ev["delivered_ts"].to_numpy(dtype="datetime64[ns]")
    cum = np.concatenate([[0], np.cumsum(ev[TARGET].to_numpy())])
    q = orders["purchase_ts"].to_numpy(dtype="datetime64[ns]")
    hi = np.searchsorted(t, q, side="left")                                  # deliveries strictly before purchase
    lo = np.searchsorted(t, q - np.timedelta64(window_days, "D"), side="left")
    n, late = hi - lo, cum[hi] - cum[lo]
    rate = (late + prior_strength * prior_rate) / (n + prior_strength)
    return pd.Series(rate, index=orders.index), pd.Series(n, index=orders.index)


def _rolling_count(ts: pd.Series, window: str) -> pd.Series:
    """Number of OTHER events in (t - window, t] for each event time t.  Events at exactly the same time count each
    other, so the result does not depend on the order of the rows.  (A positional rolling window, used before
    2026-12-10, gave tied events different counts depending on which row came first.)"""
    out = np.full(len(ts), np.nan)
    ok = ts.notna().to_numpy()
    t = ts[ok].to_numpy(dtype="datetime64[ns]")
    srt = np.sort(t)
    hi = np.searchsorted(srt, t, side="right")                                       # events at or before t
    lo = np.searchsorted(srt, t - pd.Timedelta(window).to_timedelta64(), side="right")  # events at or before t - window
    out[ok] = hi - lo - 1
    return pd.Series(out, index=ts.index)


def build_ml_dataset(prior_cutoff: str = "2018-01-01") -> pd.DataFrame:
    orders = load_silver("orders")
    items = load_silver("order_items")
    pays = load_silver("order_payments")
    prods = load_silver("products")
    custs = load_silver("customers")
    sellers = load_silver("sellers")
    zips = load_silver("zip_centroids").set_index("zip_code_prefix")

    o = orders[(orders["order_status"] == "delivered") & orders["order_delivered_customer_date"].notna()].copy()
    o = o.rename(columns={"order_purchase_timestamp": "purchase_ts", "order_delivered_customer_date": "delivered_ts"})
    delay = (o["delivered_ts"].dt.normalize() - o["order_estimated_delivery_date"].dt.normalize()).dt.days
    o[TARGET] = (delay > 0).astype(int)
    o["estimated_delivery_days"] = (o["order_estimated_delivery_date"] - o["purchase_ts"]).dt.total_seconds() / 86400
    o["approval_hours"] = (o["order_approved_at"] - o["purchase_ts"]).dt.total_seconds() / 3600
    o["purchase_month"] = o["purchase_ts"].dt.month
    o["purchase_dow"] = o["purchase_ts"].dt.dayofweek
    o["purchase_hour"] = o["purchase_ts"].dt.hour
    o["is_weekend"] = (o["purchase_dow"] >= 5).astype(int)

    # ---- items + products (basket level)
    it = items.merge(prods[["product_id", "product_category_name_english", "product_weight_g", "product_volume_cm3",
                            "product_length_cm", "product_photos_qty"]], on="product_id", how="left")
    it = it.merge(o[["order_id", "purchase_ts"]], on="order_id", how="inner")
    it["handling_window_days"] = (it["shipping_limit_date"] - it["purchase_ts"]).dt.total_seconds() / 86400
    basket = it.groupby("order_id").agg(
        item_count=("order_item_id", "size"), seller_count=("seller_id", "nunique"), product_count=("product_id", "nunique"),
        items_value=("price", "sum"), freight_value=("freight_value", "sum"),
        total_weight_g=("product_weight_g", "sum"), max_weight_g=("product_weight_g", "max"),
        total_volume_cm3=("product_volume_cm3", "sum"), max_length_cm=("product_length_cm", "max"),
        photos_qty_mean=("product_photos_qty", "mean"), handling_window_days=("handling_window_days", "max"))
    # Main item = most expensive item; equal prices -> lowest order_item_id (a rule, not the order the rows arrive in)
    main = (it.sort_values(["order_id", "price", "order_item_id"], ascending=[True, False, True], kind="stable")
            .drop_duplicates("order_id")
            .set_index("order_id")[["seller_id", "product_category_name_english"]]
            .rename(columns={"product_category_name_english": "main_category"}))
    o = o.join(basket, on="order_id").join(main, on="order_id")
    o["order_value"] = o["items_value"] + o["freight_value"]
    o["freight_share"] = o["freight_value"] / o["order_value"].replace(0, np.nan)

    # ---- payments (known at approval)
    pay = pays.groupby("order_id").agg(payment_installments_max=("payment_installments", "max"),
                                       payment_methods=("payment_type", "nunique"))
    ptype = (pays.sort_values(["order_id", "payment_value", "payment_sequential"], ascending=[True, False, True],
                              kind="stable").drop_duplicates("order_id")
             .set_index("order_id")["payment_type"].rename("payment_type_main"))
    o = o.join(pay, on="order_id").join(ptype, on="order_id")

    # ---- geography
    o = o.merge(custs[["customer_id", "customer_zip_code_prefix", "customer_state"]], on="customer_id", how="left")
    o = o.merge(sellers[["seller_id", "seller_zip_code_prefix", "seller_state"]], on="seller_id", how="left")
    o["customer_region"] = o["customer_state"].map(STATE_TO_REGION)
    o["customer_lat"] = o["customer_zip_code_prefix"].map(zips["zip_lat"])
    o["customer_lng"] = o["customer_zip_code_prefix"].map(zips["zip_lng"])
    o["seller_lat"] = o["seller_zip_code_prefix"].map(zips["zip_lat"])
    o["seller_lng"] = o["seller_zip_code_prefix"].map(zips["zip_lng"])
    o["distance_km"] = haversine_km(o["seller_lat"], o["seller_lng"], o["customer_lat"], o["customer_lng"])
    o["same_state"] = (o["customer_state"] == o["seller_state"]).astype(int)
    o["lane"] = o["seller_state"].fillna("NA") + ">" + o["customer_state"].fillna("NA")

    # ---- point-in-time historical performance (no future information)
    prior_rate = float(o.loc[o["purchase_ts"] < prior_cutoff, TARGET].mean())
    for col, k, prefix in [("seller_id", 10, "seller"), ("lane", 20, "lane"), ("customer_state", 50, "cstate")]:
        o = o.merge(_point_in_time_rate(o, col, k, prior_rate, prefix), on="order_id", how="left")
    o = o.drop(columns=["cstate_prior_deliveries"])

    # Past orders' own timings, used ONLY inside the point-in-time aggregators (never as a feature of the order itself)
    o["_hist_delivery_days"] = (o["delivered_ts"] - o["purchase_ts"]).dt.total_seconds() / 86400
    o["_hist_handover_days"] = (o["order_delivered_carrier_date"] - o["order_approved_at"]).dt.total_seconds() / 86400
    early = o["purchase_ts"] < prior_cutoff
    o = o.merge(_point_in_time_mean(o, "lane", "_hist_delivery_days", 20,
                                    float(o.loc[early, "_hist_delivery_days"].mean()), "lane_prior_mean_delivery_days"),
                on="order_id", how="left")
    o = o.merge(_point_in_time_mean(o, "seller_id", "_hist_handover_days", 10,
                                    float(o.loc[early, "_hist_handover_days"].clip(lower=0).mean()),
                                    "seller_prior_mean_handover_days"), on="order_id", how="left")
    # How generous is the promise compared with how long this lane has actually been taking?
    o["promise_margin_days"] = o["estimated_delivery_days"] - o["lane_prior_mean_delivery_days"]
    o["platform_late_rate_14d"], o["platform_deliveries_14d"] = _recent_platform_late_rate(o, 14, 50, prior_rate)
    o = o.drop(columns=["_hist_delivery_days", "_hist_handover_days"])

    # ---- load / congestion signals known at purchase time.  Computed over ALL orders placed
    # (any status), because at prediction time the platform sees every incoming order.
    allo = orders[["order_id", "order_purchase_timestamp"]].rename(columns={"order_purchase_timestamp": "purchase_ts"})
    allo["orders_last_7d"] = _rolling_count(allo["purchase_ts"], "7D")
    o = o.merge(allo[["order_id", "orders_last_7d"]], on="order_id", how="left")
    si = items.drop_duplicates(["order_id", "seller_id"]).merge(allo[["order_id", "purchase_ts"]], on="order_id")
    si = si.sort_values("purchase_ts")
    si["seller_orders_last_30d"] = (si.groupby("seller_id", group_keys=False)
                                    .apply(lambda d: _rolling_count(d["purchase_ts"], "30D")))
    o = o.merge(si[["order_id", "seller_id", "seller_orders_last_30d"]], on=["order_id", "seller_id"], how="left")

    keep = ["order_id", "purchase_ts", TARGET] + FEATURES
    ds = o[keep].sort_values(["purchase_ts", "order_id"], kind="stable").reset_index(drop=True)
    for c in CATEGORICAL_FEATURES:
        ds[c] = ds[c].fillna("unknown").astype(str)
    ML_DIR.mkdir(parents=True, exist_ok=True)
    ds.to_parquet(ML_DIR / "late_delivery_dataset.parquet", index=False)
    log.info("ML dataset: %d rows, %d features, late rate %.4f", len(ds), len(FEATURES), ds[TARGET].mean())
    return ds


def temporal_split(ds: pd.DataFrame, valid_start="2018-01-01", test_start="2018-04-01", end="2018-09-01"):
    ds = ds[ds["purchase_ts"] < end]
    train = ds[ds["purchase_ts"] < valid_start]
    valid = ds[(ds["purchase_ts"] >= valid_start) & (ds["purchase_ts"] < test_start)]
    test = ds[ds["purchase_ts"] >= test_start]
    return train, valid, test
