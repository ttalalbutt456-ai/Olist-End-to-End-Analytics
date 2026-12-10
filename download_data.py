"""Download the Olist dataset from Kaggle and extract the 9 CSV files to data/raw/csv.

The dataset (olistbr/brazilian-ecommerce, CC BY-NC-SA 4.0) is downloadable anonymously from the public
Kaggle endpoint below; no credentials are needed or stored.  SHA-256 checksums recorded at project start
(2026-12-07) are verified so a changed upstream file is detected instead of silently used.

    python download_data.py            # skip if the files are already present and verified
    python download_data.py --force    # re-download
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"
ZIP_SHA256 = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
CSV_SHA256 = {
    "olist_customers_dataset.csv": "983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2",
    "olist_geolocation_dataset.csv": "b514f6fc991b9566aeba02aa5d67e2c3630f034b60a0e05aa0d082a3b66d88d6",
    "olist_order_items_dataset.csv": "0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279",
    "olist_order_payments_dataset.csv": "4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0",
    "olist_order_reviews_dataset.csv": "012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7",
    "olist_orders_dataset.csv": "8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf",
    "olist_products_dataset.csv": "3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc",
    "olist_sellers_dataset.csv": "1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e",
    "product_category_name_translation.csv": "a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verified() -> bool:
    csv_dir = RAW / "csv"
    return all((csv_dir / n).exists() and sha256(csv_dir / n) == h for n, h in CSV_SHA256.items())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if verified() and not a.force:
        print("All 9 CSV files present and checksums match - nothing to do.")
        return 0
    RAW.mkdir(parents=True, exist_ok=True)
    zpath = RAW / "brazilian-ecommerce.zip"
    print("Downloading", URL)
    req = urllib.request.Request(URL, headers={"User-Agent": "olist-analytics-student-project"})
    with urllib.request.urlopen(req, timeout=600) as r, zpath.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    got = sha256(zpath)
    if got != ZIP_SHA256:
        print(f"WARNING: archive checksum differs from the one recorded at project start ({got}).")
    with zipfile.ZipFile(zpath) as z:
        bad = z.testzip()
        if bad:
            print("Corrupt member:", bad)
            return 1
        z.extractall(RAW / "csv")
    if not verified():
        print("ERROR: extracted CSV checksums differ from the recorded ones - upstream data changed.")
        return 1
    print("Download verified: 9 CSV files in", RAW / "csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
