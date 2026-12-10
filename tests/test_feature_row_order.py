"""The ML features must not depend on the order in which the Silver rows arrive.

Found on 2026-12-10, when the Fabric ML notebook (which reads Silver through Spark, in a different row order) built a
dataset with the same orders and labels but different values in some feature columns.  Two tie-breaks used the input
order: the order's "main" item (most expensive item; equal prices -> first row read), which can switch the order's
seller, seller state and lane - and then every later order's running "prior deliveries" count for that seller or lane
moves by one; and the 7- and 30-day rolling order counts, which gave orders with the same timestamp different counts
by position.  Both now follow explicit rules (lowest order_item_id; tied orders count each other), the payment-type
tie-break uses payment_sequential, and the dataset is sorted by (purchase_ts, order_id).  The models were re-trained
on the fixed features (documentation/ml_documentation.md).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from olist import cleaning, features


def _build(mp: pytest.MonkeyPatch, folder, seed: int | None) -> pd.DataFrame:
    original = cleaning.load_silver

    def load(table: str) -> pd.DataFrame:
        df = original(table)
        return df if seed is None else df.sample(frac=1, random_state=seed).reset_index(drop=True)

    mp.setattr(features, "load_silver", load)
    mp.setattr(features, "ML_DIR", folder / f"ml_{seed}")   # never overwrite data/ml/
    return features.build_ml_dataset().sort_values("order_id").reset_index(drop=True)


@pytest.fixture(scope="module")
def datasets(tmp_path_factory):
    folder = tmp_path_factory.mktemp("row_order")
    with pytest.MonkeyPatch.context() as mp:
        stored = _build(mp, folder, None)
        shuffled = _build(mp, folder, 1)
    return stored, shuffled


def _differing_columns(a: pd.DataFrame, b: pd.DataFrame) -> dict[str, int]:
    out = {}
    for c in a.columns:
        x, y = a[c], b[c]
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            n = int((~np.isclose(x.astype(float), y.astype(float), rtol=1e-9, atol=1e-9, equal_nan=True)).sum())
        else:
            n = int((x.astype(str) != y.astype(str)).sum())
        if n:
            out[c] = n
    return out


def test_orders_and_labels_do_not_depend_on_row_order(datasets):
    stored, shuffled = datasets
    assert list(stored["order_id"]) == list(shuffled["order_id"])
    assert stored[features.TARGET].equals(shuffled[features.TARGET])


def test_features_do_not_depend_on_row_order(datasets):
    stored, shuffled = datasets
    assert _differing_columns(stored, shuffled) == {}
