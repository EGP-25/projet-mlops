"""Évaluation du candidat sur le jeu de test uniquement."""

from __future__ import annotations

import json
import logging

import joblib
import mlflow
import pandas as pd

from aml.config import load_params, require_budget
from aml.logging_setup import setup_logging
from aml.models.metrics import (
    circuit_recall_at_k,
    max_recall_at_k,
    pr_auc,
    precision_at_k_per_day,
    recall_at_k_per_day,
    roc_auc,
)
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def score_frame(frame: pd.DataFrame, model, preprocessor) -> pd.DataFrame:
    matrix = preprocessor.transform(frame)
    scores = model.predict_proba(matrix)[:, 1]
    scored = frame[["tx_id", "ts", "label"]].copy()
    scored["risk_score"] = scores
    return scored


def evaluate_candidate() -> dict:
    params = load_params()
    k = require_budget()
    candidate = ROOT / "models" / "candidate"
    model = joblib.load(candidate / "model.joblib")
    preprocessor = joblib.load(candidate / "preprocessor.joblib")
    threshold = json.loads((candidate / "threshold.json").read_text(encoding="utf-8"))["threshold"]
    test = pd.read_parquet(ROOT / "data" / "processed" / "test.parquet")
    scored = score_frame(test, model, preprocessor)
    metrics = {
        "k": k,
        "threshold": threshold,
        "pr_auc": pr_auc(test["label"].to_numpy(), scored["risk_score"].to_numpy()),
        "roc_auc": roc_auc(test["label"].to_numpy(), scored["risk_score"].to_numpy()),
        "recall_at_k": recall_at_k_per_day(scored, "risk_score", k),
        "precision_at_k": precision_at_k_per_day(scored, "risk_score", k),
        "max_recall_at_k": max_recall_at_k(scored, k),
        "end_date": params["data"]["end_date"],
        "n_test": int(len(test)),
        "test_positives": int(test["label"].sum()),
    }
    circuits_path = ROOT / "data" / "interim" / "circuits.parquet"
    if circuits_path.exists():
        metrics["circuit_recall_at_k"] = circuit_recall_at_k(scored, pd.read_parquet(circuits_path), "risk_score", k)
    baseline_path = ROOT / "reports" / "baseline_metrics.json"
    if baseline_path.exists():
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        metrics["baseline_v0_recall_at_k"] = baseline.get("test_recall_at_k")
        if baseline.get("test_recall_at_k") is not None:
            metrics["gain_vs_baseline_v0"] = metrics["recall_at_k"] - float(baseline["test_recall_at_k"])
    logreg_path = ROOT / "models" / "logreg_full" / "model.joblib"
    if logreg_path.exists():
        bundle = joblib.load(logreg_path)
        logreg_scored = score_frame(test, bundle["model"], bundle["preprocessor"])
        metrics["logreg_full_recall_at_k"] = recall_at_k_per_day(logreg_scored, "risk_score", k)
    # Courbe précision-rappel simplifiée
    order = scored.sort_values("risk_score", ascending=False)
    curve = []
    tp = 0
    positives = max(int(order["label"].sum()), 1)
    for i, label in enumerate(order["label"].to_numpy(), start=1):
        tp += int(label)
        curve.append({"k": i, "precision": tp / i, "recall": tp / positives})
        if i >= 5000:
            break
    reports = ROOT / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(curve).to_csv(reports / "pr_curve.csv", index=False)
    (reports / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    run_id_file = candidate / "run_id.txt"
    if run_id_file.exists():
        mlflow.set_tracking_uri(params["mlflow"]["tracking_uri"])
        with mlflow.start_run(run_id=run_id_file.read_text(encoding="utf-8").strip()):
            logged = {
                f"test_{key}": float(val)
                for key, val in metrics.items()
                if isinstance(val, (int, float))
            }
            mlflow.log_metrics(logged)
    return metrics


def main() -> None:
    setup_logging()
    metrics = evaluate_candidate()
    LOGGER.info("Test recall_at_k=%.4f pr_auc=%.4f", metrics["recall_at_k"], metrics["pr_auc"])


if __name__ == "__main__":
    main()
