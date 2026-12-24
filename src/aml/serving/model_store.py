"""Chargement du modèle exporté, sans MLflow."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd

from aml.explain.shap_explainer import explain_matrix, top_reasons, warm_explainer
from aml.serving.settings import model_dir


class ModelStore:
    """Conteneur du champion exporté."""

    def __init__(self, directory: Path | None = None):
        self.directory = directory or model_dir()
        self.model = None
        self.preprocessor = None
        self.schema: dict = {}
        self.threshold = 0.5
        self.info: dict = {}
        self.demo: pd.DataFrame | None = None

    @property
    def ready(self) -> bool:
        return self.model is not None and self.preprocessor is not None

    def load(self) -> None:
        model_path = self.directory / "model.joblib"
        prep_path = self.directory / "preprocessor.joblib"
        if not model_path.exists() or not prep_path.exists():
            self.model = None
            self.preprocessor = None
            return
        self.model = joblib.load(model_path)
        self.preprocessor = joblib.load(prep_path)
        self.schema = json.loads((self.directory / "feature_schema.json").read_text(encoding="utf-8"))
        self.threshold = float(json.loads((self.directory / "threshold.json").read_text(encoding="utf-8"))["threshold"])
        info_path = self.directory / "model_info.json"
        self.info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
        demo_path = self.directory / "demo_features.parquet"
        self.demo = pd.read_parquet(demo_path) if demo_path.exists() else None
        warm_explainer(self.model)

    def score_frame(
        self,
        frame: pd.DataFrame,
        detailed_reasons: bool = False,
        explain: bool = True,
    ) -> list[dict]:
        if not self.ready:
            raise RuntimeError("Modèle introuvable.")
        features = self.schema["features"]
        matrix = self.preprocessor.transform(frame)
        scores = self.model.predict_proba(matrix)[:, 1]
        raw_scores = raw_score_vector(self.model, matrix)
        shap_values = explain_matrix(self.model, matrix) if explain else None
        version = str(self.info.get("model_version", "unknown"))
        results = []
        for i, score in enumerate(scores):
            if shap_values is None:
                reason_payload: list[dict] = []
            else:
                reasons = top_reasons(features, frame.iloc[i], shap_values[i], k=3)
                if detailed_reasons:
                    reason_payload = reasons
                else:
                    reason_payload = [{"feature": item["feature"], "text": item["text"]} for item in reasons]
            tx_id = int(frame.iloc[i]["tx_id"]) if "tx_id" in frame.columns else i
            results.append(
                {
                    "tx_id": tx_id,
                    "risk_score": float(score),
                    "raw_score": float(raw_scores[i]),
                    "is_alert": float(score) >= self.threshold,
                    "threshold": self.threshold,
                    "reasons": reason_payload,
                    "model_version": version,
                }
            )
        return results


def served_version(directory: Path | None = None) -> str | None:
    """Version du modèle servi, sans charger le modèle."""
    path = (directory or model_dir()) / "model_info.json"
    if not path.exists():
        return None
    version = json.loads(path.read_text(encoding="utf-8")).get("model_version")
    return None if version is None else str(version)


def directory_for_version(version: str | None) -> Path:
    """Dossier du modèle qui a produit une alerte, ou modèle servi si l'archive manque."""
    current = model_dir()
    if version is None or not str(version).isdigit() or str(version) == served_version(current):
        return current
    archived = current.parent / "versions" / str(version)
    return archived if (archived / "model.joblib").exists() else current


def raw_score_vector(model, matrix):
    """Extrait le score brut du modèle, avant la sigmoïde de predict_proba."""
    if type(model).__module__.startswith("xgboost"):
        return model.predict(matrix, output_margin=True)
    if hasattr(model, "predict"):
        try:
            return model.predict(matrix, raw_score=True)
        except TypeError:
            pass
    booster = getattr(model, "booster_", None)
    if booster is not None:
        return booster.predict(matrix, raw_score=True)
    raise RuntimeError("Score brut indisponible.")
