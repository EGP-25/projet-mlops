"""Construction de features.parquet."""

from __future__ import annotations

import json
import logging
import time

import pandas as pd

from aml.config import load_params
from aml.data.validate import validate_features
from aml.features.graph import add_graph_features
from aml.features.names import all_feature_names, categorical_features, window_feature_names
from aml.features.windows import add_window_features, tx_level_features
from aml.logging_setup import setup_logging
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def build_features(frame: pd.DataFrame, include_history: bool = True) -> pd.DataFrame:
    """Construit les features. include_history=False limite au niveau transaction."""
    featured = tx_level_features(frame)
    if include_history:
        featured = add_window_features(featured)
        featured = add_graph_features(featured)
    keep = ["tx_id", "ts", "src_account", "dst_account", "src_bank", "label"]
    features = all_feature_names() if include_history else [
        "log_amount_paid",
        "amount_ratio",
        "is_cross_currency",
        "is_same_bank",
        "is_self_transfer",
        "hour",
        "dayofweek",
        "payment_format",
        "currency_paid",
    ]
    cols = [c for c in keep + features if c in featured.columns]
    result = featured[cols].copy()
    categorical = set(categorical_features())
    for col in result.columns:
        if col in categorical or col in {"src_account", "dst_account", "src_bank"}:
            continue
        if col in {"tx_id", "ts", "label"}:
            continue
        result[col] = pd.to_numeric(result[col], errors="coerce").astype("float32")
    return result


def coverage_report(frame: pd.DataFrame) -> dict:
    """Part des lignes dont chaque feature de fenêtre est non nulle."""
    report = {}
    for name in window_feature_names():
        if name not in frame.columns:
            continue
        series = pd.to_numeric(frame[name], errors="coerce")
        report[name] = float((series.fillna(0) != 0).mean())
    return report


FEATURE_INPUT_COLUMNS = [
    "tx_id",
    "ts",
    "src_bank",
    "dst_bank",
    "src_account",
    "dst_account",
    "amount_received",
    "amount_paid",
    "currency_received",
    "currency_paid",
    "payment_format",
    "label",
]


def main() -> None:
    setup_logging()
    params = load_params()
    src = ROOT / "data" / "interim" / "transactions.parquet"
    frame = pd.read_parquet(src, columns=FEATURE_INPUT_COLUMNS)
    started = time.perf_counter()
    featured = build_features(frame, include_history=True)
    validate_features(featured)
    elapsed_min = (time.perf_counter() - started) / 60.0
    out = ROOT / "data" / "processed" / "features.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    featured.to_parquet(out, index=False)
    coverage = coverage_report(featured)
    coverage["elapsed_minutes"] = elapsed_min
    coverage["max_minutes"] = params["features"]["max_minutes"]
    report = ROOT / "reports" / "features_coverage.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(coverage, indent=2), encoding="utf-8")
    LOGGER.info("Features écrites en %.2f min", elapsed_min)
    if elapsed_min > float(params["features"]["max_minutes"]):
        raise RuntimeError("Budget de temps de l'étape features dépassé.")


if __name__ == "__main__":
    main()
