import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture(scope="session")
def silver():
    from olist.cleaning import load_silver
    names = ["customers", "sellers", "geolocation", "zip_centroids", "orders", "order_items",
             "order_payments", "order_reviews", "products", "category_translation"]
    return {n: load_silver(n) for n in names}


@pytest.fixture(scope="session")
def gold():
    from olist.config import GOLD_DIR
    from olist.utils import read_delta
    names = ["dim_date", "dim_customer", "dim_seller", "dim_product", "fact_orders", "fact_order_items"]
    return {n: read_delta(GOLD_DIR / n) for n in names}
