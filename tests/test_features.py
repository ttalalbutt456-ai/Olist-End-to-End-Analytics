"""Feature pipeline: leakage safety, point-in-time correctness, chronological split."""
import numpy as np
import pandas as pd
import pytest

from olist.config import ML_DIR
from olist.features import (FEATURES, FORBIDDEN_FEATURES, TARGET, _point_in_time_mean, _point_in_time_rate,
                            _recent_platform_late_rate, _rolling_count,
                            temporal_split)


@pytest.fixture(scope="module")
def ds():
    return pd.read_parquet(ML_DIR / "late_delivery_dataset.parquet")


def test_no_forbidden_features():
    assert not set(FEATURES) & FORBIDDEN_FEATURES


def test_dataset_columns_and_target(ds):
    assert set(FEATURES) <= set(ds.columns)
    assert set(ds[TARGET].unique()) <= {0, 1}
    assert ds["order_id"].is_unique


def test_point_in_time_rate_uses_only_past_deliveries():
    o = pd.DataFrame({
        "order_id": ["a", "b", "c", "d"], "seller_id": ["s"] * 4,
        "purchase_ts": pd.to_datetime(["2018-01-01", "2018-01-02", "2018-01-20", "2018-01-03"]),
        "delivered_ts": pd.to_datetime(["2018-01-10", "2018-01-15", "2018-01-25", "2018-01-04"]),
        "is_late": [1, 0, 1, 1]})
    r = _point_in_time_rate(o, "seller_id", prior_strength=0.0, prior_rate=0.0, prefix="seller").set_index("order_id")
    # order c (purchased 01-20) sees deliveries of d (01-04, late), a (01-10, late), b (01-15, on time)
    assert r.loc["c", "seller_prior_deliveries"] == 3
    assert r.loc["c", "seller_prior_late_rate"] == pytest.approx(2 / 3)
    # order b (purchased 01-02) has seen nothing delivered yet
    assert r.loc["b", "seller_prior_deliveries"] == 0
    # order d purchased 01-03: still nothing delivered before it
    assert r.loc["d", "seller_prior_deliveries"] == 0


def test_point_in_time_mean_uses_only_finished_past_orders():
    o = pd.DataFrame({
        "order_id": ["a", "b", "c"], "lane": ["L"] * 3,
        "purchase_ts": pd.to_datetime(["2018-01-01", "2018-01-02", "2018-01-20"]),
        "delivered_ts": pd.to_datetime(["2018-01-10", "2018-01-25", "2018-01-30"]),
        "days": [9.0, 23.0, 10.0]})
    r = _point_in_time_mean(o, "lane", "days", prior_strength=0.0, prior_mean=0.0, name="m").set_index("order_id")
    # c (purchased 01-20) sees only a (delivered 01-10); b is delivered after c's purchase; its own value never used
    assert r.loc["c", "m"] == pytest.approx(9.0)
    # with a prior and no history the prior is returned
    r2 = _point_in_time_mean(o, "lane", "days", prior_strength=5.0, prior_mean=12.0, name="m").set_index("order_id")
    assert r2.loc["a", "m"] == pytest.approx(12.0)
    assert r2.loc["c", "m"] == pytest.approx((9.0 + 5 * 12.0) / 6)


def test_recent_platform_late_rate_window():
    o = pd.DataFrame({
        "purchase_ts": pd.to_datetime(["2018-01-01", "2018-01-02", "2018-01-03", "2018-02-01"]),
        "delivered_ts": pd.to_datetime(["2018-01-05", "2018-01-08", "2018-01-30", "2018-02-10"]),
        TARGET: [1, 0, 1, 0]})
    rate, n = _recent_platform_late_rate(o, window_days=14, prior_strength=0.0, prior_rate=0.0)
    # order 4 (purchased 02-01): deliveries in (01-18, 02-01) -> only the 01-30 one (late)
    assert n.iloc[3] == 1 and rate.iloc[3] == pytest.approx(1.0)
    # order 1 (purchased 01-01): nothing delivered yet; its own later delivery is not counted
    assert n.iloc[0] == 0


def test_rolling_count_excludes_self():
    ts = pd.Series(pd.to_datetime(["2018-01-01", "2018-01-02", "2018-01-10"]))
    assert _rolling_count(ts, "7D").tolist() == [0, 1, 0]


def test_split_is_chronological(ds):
    tr, va, te = temporal_split(ds)
    assert tr["purchase_ts"].max() < va["purchase_ts"].min()
    assert va["purchase_ts"].max() < te["purchase_ts"].min()
    assert len(set(tr["order_id"]) & set(te["order_id"])) == 0


def test_estimated_days_positive(ds):
    assert (ds["estimated_delivery_days"] > 0).mean() > 0.999
