"""Référence J1 : régression logistique sur les features de niveau transaction."""

from __future__ import annotations

import json
import logging

import joblib
import pandas as pd
from sklearn.linear_model import LogisticRegression

from aml.config import load_params, require_budget
from aml.data.split import temporal_split
from aml.features.names import TX_FEATURES
from aml.features.windows import tx_level_features
from aml.logging_setup import setup_logging
from aml.models.metrics import max_recall_at_k, pr_auc, precision_at_k_per_day, recall_at_k_per_day, roc_auc
from aml.models.preprocess import Preprocessor
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def train_baseline_v0(transactions: pd.DataFrame) -> dict:
    """Entraîne baseline_v0 et renvoie les métriques valid/test."""
    params = load_params()
    k = require_budget()
    featured = tx_level_features(transactions)
    del transactions
    split_cfg = params["split"]
    train, valid, test, meta = temporal_split(
        featured,
        split_cfg["train_frac"],
        split_cfg["valid_frac"],
        split_cfg["label_delay"],
    )
    preprocessor = Preprocessor(TX_FEATURES, scale=True).fit(train)
    x_train = preprocessor.transform(train)
    x_valid = preprocessor.transform(valid)
    x_test = preprocessor.transform(test)
    model = LogisticRegression(
        C=float(params["model"]["logreg"]["C"]),
        max_iter=int(params["model"]["logreg"]["max_iter"]),
        class_weight=params["model"]["logreg"]["class_weight"],
        random_state=int(params["model"]["seed"]),
    )
    model.fit(x_train, train["label"].to_numpy())
    metrics = {"split": meta, "k": k, "model": "baseline_v0"}
    for name, part, matrix in (("valid", valid, x_valid), ("test", test, x_test)):
        scores = model.predict_proba(matrix)[:, 1]
        scored = part[["tx_id", "ts", "label"]].copy()
        scored["risk_score"] = scores
        metrics[f"{name}_recall_at_k"] = recall_at_k_per_day(scored, "risk_score", k)
        metrics[f"{name}_precision_at_k"] = precision_at_k_per_day(scored, "risk_score", k)
        metrics[f"{name}_max_recall_at_k"] = max_recall_at_k(scored, k)
        metrics[f"{name}_pr_auc"] = pr_auc(part["label"].to_numpy(), scores)
        metrics[f"{name}_roc_auc"] = roc_auc(part["label"].to_numpy(), scores)
    out_dir = ROOT / "models" / "baseline_v0"
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "preprocessor": preprocessor, "features": TX_FEATURES}, out_dir / "model.joblib")
    return metrics


def main() -> None:
    setup_logging()
    columns = [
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
    transactions = pd.read_parquet(ROOT / "data" / "interim" / "transactions.parquet", columns=columns)
    metrics = train_baseline_v0(transactions)
    report = ROOT / "reports" / "baseline_metrics.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(metrics, indent=2, default=str), encoding="utf-8")
    LOGGER.info("baseline_v0 test recall_at_k=%.4f", metrics["test_recall_at_k"])


if __name__ == "__main__":
    main()
