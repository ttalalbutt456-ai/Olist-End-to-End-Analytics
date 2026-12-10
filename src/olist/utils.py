"""Shared helpers: logging, Delta/Parquet I/O, JSON reports."""
from __future__ import annotations

import json
import logging
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow as pa

from .config import EVIDENCE_DIR

_LOG_DIR = EVIDENCE_DIR / "execution_logs"


def get_logger(name: str) -> logging.Logger:
    """Logger that writes to stdout and to evidence/execution_logs/<name>.log."""
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    fh = logging.FileHandler(_LOG_DIR / f"{name}.log", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_safe(o):
    """NaN/inf are not valid JSON - write them as null so every result file parses with strict readers."""
    if isinstance(o, dict):
        return {k: _json_safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_json_safe(v) for v in o]
    if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        return None
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):   # numpy scalars
        try:
            return _json_safe(o.item())
        except (ValueError, AttributeError):
            return o
    return o


def write_json(obj, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_json_safe(obj), indent=2, default=str, allow_nan=False), encoding="utf-8")
    return path


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------
# Delta Lake I/O.  Fabric Lakehouse tables are Delta tables, so writing Delta locally keeps
# the local medallion layers format-compatible with OneLake (they can be uploaded as-is).
# ------------------------------------------------------------------------------------------
def _to_arrow(df: pd.DataFrame) -> pa.Table:
    return pa.Table.from_pandas(df, preserve_index=False)


def write_delta(df: pd.DataFrame, path: Path, mode: str = "overwrite",
                schema_mode: str | None = None) -> None:
    from deltalake import write_deltalake
    path.parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"mode": mode}
    if schema_mode:
        kwargs["schema_mode"] = schema_mode
    elif mode == "overwrite":
        kwargs["schema_mode"] = "overwrite"
    write_deltalake(str(path), _to_arrow(df), **kwargs)


def read_delta(path: Path, version: int | None = None) -> pd.DataFrame:
    from deltalake import DeltaTable
    dt = DeltaTable(str(path), version=version) if version is not None else DeltaTable(str(path))
    return dt.to_pandas()


def delta_history(path: Path) -> list[dict]:
    from deltalake import DeltaTable
    return DeltaTable(str(path)).history()


def reset_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def df_to_markdown(df: pd.DataFrame, floatfmt: str = ",.2f", index: bool = False) -> str:
    """Small markdown table renderer (avoids the optional 'tabulate' dependency)."""
    d = df.reset_index() if index else df
    cols = [str(c) for c in d.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, row in d.iterrows():
        cells = []
        for v in row.tolist():
            if isinstance(v, float):
                cells.append(format(v, floatfmt))
            elif isinstance(v, int) and not isinstance(v, bool):
                cells.append(f"{v:,}")
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
