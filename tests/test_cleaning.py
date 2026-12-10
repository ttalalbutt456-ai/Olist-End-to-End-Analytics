"""Silver layer: typing, standardisation, de-duplication, flags."""
import pandas as pd

from olist.cleaning import latest_batch_dedup, pad_zip, strip_accents


def test_zip_prefix_padded(silver):
    for t, c in [("customers", "customer_zip_code_prefix"), ("sellers", "seller_zip_code_prefix"),
                 ("geolocation", "geolocation_zip_code_prefix")]:
        assert silver[t][c].str.fullmatch(r"\d{5}").all()


def test_pad_zip_and_accents():
    assert pad_zip(pd.Series(["1037", "12345"])).tolist() == ["01037", "12345"]
    assert strip_accents(pd.Series(["são paulo"])).iloc[0] == "sao paulo"


def test_types(silver):
    o = silver["orders"]
    assert pd.api.types.is_datetime64_any_dtype(o["order_purchase_timestamp"])
    assert pd.api.types.is_float_dtype(silver["order_items"]["price"])
    assert silver["order_reviews"]["review_score"].between(1, 5).all()


def test_keys_unique(silver):
    assert silver["orders"]["order_id"].is_unique
    assert silver["customers"]["customer_id"].is_unique
    assert not silver["order_items"].duplicated(["order_id", "order_item_id"]).any()
    assert not silver["geolocation"].duplicated(["geolocation_zip_code_prefix", "geolocation_lat",
                                                 "geolocation_lng", "geolocation_city", "geolocation_state"]).any()


def test_products_renamed_and_translated(silver):
    p = silver["products"]
    assert "product_name_length" in p and "product_name_lenght" not in p
    categorised = p["product_category_name"].notna()
    assert p.loc[categorised, "product_category_name_english"].notna().all()


def test_one_latest_review_per_order(silver):
    r = silver["order_reviews"]
    assert (r.groupby("order_id")["is_latest_review_for_order"].sum() == 1).all()


def test_latest_batch_wins():
    df = pd.DataFrame({"k": ["a", "a", "b"], "v": [1, 2, 3], "_ingested_at": ["t1", "t2", "t1"],
                       "_source_row": [1, 1, 2]})
    out = latest_batch_dedup(df, ["k"]).set_index("k")["v"].to_dict()
    assert out == {"a": 2, "b": 3}


def test_regions_assigned(silver):
    assert silver["customers"]["customer_region"].notna().all()
    assert set(silver["customers"]["customer_region"]) == {"North", "Northeast", "Central-West", "Southeast", "South"}
