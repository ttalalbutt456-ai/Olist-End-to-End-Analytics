"""Validate every PBIR JSON file of a report folder against Microsoft's published JSON schemas.

Schemas are downloaded once from developer.microsoft.com/json-schemas/fabric/item/report/definition/... into a local
cache folder (pass --schemas); each file's own "$schema" URL decides which schema it is checked against.

    python powerbi/tools/validate_pbir.py --report powerbi/OlistAnalytics/OlistAnalytics.Report --schemas <cache>
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry, Resource

BASE = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/"


def load_schema(url: str, cache: Path) -> dict:
    rel = url.replace(BASE, "")
    local = cache / rel
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as r:
            local.write_bytes(r.read())
    return json.loads(local.read_text(encoding="utf-8"))


def retrieve(cache: Path):
    def _r(uri: str):
        return Resource.from_contents(load_schema(uri, cache))
    return _r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--schemas", type=Path, required=True)
    a = ap.parse_args()
    registry = Registry(retrieve=retrieve(a.schemas))
    files = sorted(a.report.joinpath("definition").rglob("*.json"))
    errors = 0
    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        url = doc.get("$schema")
        if not url:
            print("NO $schema:", f)
            errors += 1
            continue
        v = Draft7Validator(load_schema(url, a.schemas), registry=registry)
        errs = sorted(v.iter_errors(doc), key=lambda e: list(e.path))
        for e in errs[:5]:
            print(f"INVALID {f.relative_to(a.report)} at {'/'.join(map(str, e.path))}: {e.message[:300]}")
        errors += len(errs)
    print(f"validated {len(files)} files, {errors} schema errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
