"""Gold star schema: grain, keys, referential integrity, reconciliation (no double counting)."""
import numpy as np


def test_fact_items_grain(gold, silver):
    fi = gold["fact_order_items"]
    assert len(fi) == len(silver["order_items"])
    assert not fi.duplicated(["order_id", "order_item_id"]).any()
    assert fi["order_item_key"].is_unique


def test_fact_orders_grain(gold, silver):
    fo = gold["fact_orders"]
    assert len(fo) == len(silver["orders"])
    assert fo["order_id"].is_unique and fo["order_key"].is_unique


def test_dimension_keys_unique(gold):
    for d, k in [("dim_customer", "customer_key"), ("dim_seller", "seller_key"),
                 ("dim_product", "product_key"), ("dim_date", "date_key")]:
        assert gold[d][k].is_unique


def test_referential_integrity(gold):
    fi, fo = gold["fact_order_items"], gold["fact_orders"]
    assert fi["customer_key"].isin(gold["dim_customer"]["customer_key"]).all()
    assert fi["seller_key"].isin(gold["dim_seller"]["seller_key"]).all()
    assert fi["product_key"].isin(gold["dim_product"]["product_key"]).all()
    assert fi["purchase_date_key"].isin(gold["dim_date"]["date_key"]).all()
    assert fo["customer_key"].isin(gold["dim_customer"]["customer_key"]).all()
    assert fo["purchase_date_key"].isin(gold["dim_date"]["date_key"]).all()
    # no fact row needed the Unknown member
    assert (fi[["customer_key", "seller_key", "product_key"]] > 0).all().all()


def test_revenue_reconciles_to_silver(gold, silver):
    assert np.isclose(gold["fact_order_items"]["price"].sum(), silver["order_items"]["price"].sum())
    assert np.isclose(gold["fact_order_items"]["freight_value"].sum(), silver["order_items"]["freight_value"].sum())
    # order-level item value equals the sum of its lines (no double counting between facts)
    fo = gold["fact_orders"].set_index("order_id")["items_value"].dropna()
    fi = gold["fact_order_items"].groupby("order_id")["price"].sum()
    assert np.allclose(fo.sort_index(), fi.loc[fo.index].sort_index())


def test_payments_reconcile(gold, silver):
    assert np.isclose(gold["fact_orders"]["payment_value"].sum(), silver["order_payments"]["payment_value"].sum())


def test_late_flag_definition(gold):
    fo = gold["fact_orders"]
    assert not (fo["is_late"] & ~fo["is_delivered"]).any()
    d = fo[fo["is_delivered"]]
    assert ((d["delay_days"] > 0) == d["is_late"]).all()


def test_date_dimension_covers_facts(gold):
    dd = gold["dim_date"]
    assert dd["date"].min().year == 2016 and dd["date"].max().year == 2018
    assert len(dd) == 1096
