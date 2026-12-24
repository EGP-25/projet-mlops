"""Calcule l'écart entre groupes sur le jeu de test, ou sur le champion de démonstration."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.explain.fairness import write_fairness  # noqa: E402


def main() -> None:
    test_path = ROOT / "data" / "processed" / "test.parquet"
    train_path = ROOT / "data" / "processed" / "train.parquet"
    model_path = ROOT / "models" / "candidate" / "model.joblib"
    prep_path = ROOT / "models" / "candidate" / "preprocessor.joblib"
    threshold_path = ROOT / "models" / "candidate" / "threshold.json"
    if not test_path.exists():
        test_path = ROOT / "artifacts" / "champion" / "demo_features.parquet"
        train_path = test_path
        model_path = ROOT / "artifacts" / "champion" / "model.joblib"
        prep_path = ROOT / "artifacts" / "champion" / "preprocessor.joblib"
        threshold_path = ROOT / "artifacts" / "champion" / "threshold.json"
    if not test_path.exists() or not model_path.exists():
        raise SystemExit("Aucun jeu de test ni champion de démonstration.")
    frame = pd.read_parquet(test_path)
    train = pd.read_parquet(train_path, columns=["currency_paid", "src_bank"])
    model = joblib.load(model_path)
    preprocessor = joblib.load(prep_path)
    threshold = float(json.loads(threshold_path.read_text(encoding="utf-8"))["threshold"])
    scored = frame.copy()
    scored["risk_score"] = model.predict_proba(preprocessor.transform(frame))[:, 1]
    report = write_fairness(scored, train, threshold)
    print(json.dumps({"groups": list(report["groups"])}, indent=2))


if __name__ == "__main__":
    main()
