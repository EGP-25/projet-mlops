"""Importance SHAP globale sur un échantillon du jeu de test."""

from __future__ import annotations

import sys
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.explain.shap_explainer import explain_matrix  # noqa: E402
from aml.features.names import all_feature_names  # noqa: E402


def main() -> None:
    test_path = ROOT / "data" / "processed" / "test.parquet"
    model_path = ROOT / "models" / "candidate" / "model.joblib"
    prep_path = ROOT / "models" / "candidate" / "preprocessor.joblib"
    if not test_path.exists() or not model_path.exists():
        raise SystemExit("Test ou candidat absent : lancer train et evaluate avant SHAP global.")
    frame = pd.read_parquet(test_path)
    sample = frame.sample(n=min(2000, len(frame)), random_state=42)
    model = joblib.load(model_path)
    preprocessor = joblib.load(prep_path)
    matrix = preprocessor.transform(sample)
    values = explain_matrix(model, matrix)
    importance = np.abs(values).mean(axis=0)
    order = np.argsort(importance)[-15:]
    names = all_feature_names()
    fig, axis = plt.subplots(figsize=(8, 6))
    axis.barh([names[i] for i in order], importance[order])
    axis.set_xlabel("Moyenne des |SHAP|")
    axis.set_title("Importance SHAP sur un échantillon du test")
    fig.tight_layout()
    out = ROOT / "reports" / "shap_global.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=120)
    plt.close(fig)
    print(out)


if __name__ == "__main__":
    main()
