"""Entraînement du modèle principal, sans lecture du jeu de test."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import joblib
import mlflow
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier

from aml.config import load_params, require_budget
from aml.features.names import all_feature_names, categorical_features
from aml.logging_setup import setup_logging
from aml.models.lineage import lineage_tags
from aml.models.metrics import (
    choose_threshold_for_budget,
    max_recall_at_k,
    pr_auc,
    precision_at_k_per_day,
    recall_at_k_per_day,
    roc_auc,
)
from aml.models.preprocess import Preprocessor
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def _scale_pos_weight(labels: np.ndarray, weighting: str) -> float | None:
    if weighting != "auto":
        return None
    positives = max(int(labels.sum()), 1)
    negatives = max(int(len(labels) - positives), 1)
    return negatives / positives


def main_model_name() -> str:
    """Famille du modèle principal, lue dans params.yaml (`model.main`)."""
    name = str(load_params()["model"]["main"])
    if name not in ("lightgbm", "xgboost"):
        raise ValueError(f"model.main inconnu : {name}")
    return name


def build_estimator(name: str, scale_pos_weight: float | None = None):
    """Construit le modèle demandé avec les hyperparamètres de params.yaml."""
    cfg = load_params()["model"]
    options = dict(cfg[name])
    if scale_pos_weight is not None:
        options["scale_pos_weight"] = scale_pos_weight
    seed = int(cfg["seed"])
    if name == "xgboost":
        return XGBClassifier(random_state=seed, eval_metric="aucpr", **options)
    return LGBMClassifier(random_state=seed, verbosity=-1, **options)


def train_main_model(train: pd.DataFrame, valid: pd.DataFrame, name: str | None = None) -> dict:
    """Ajuste le modèle principal sur le train et mesure la validation."""
    params = load_params()
    kind = name or main_model_name()
    features = all_feature_names()
    preprocessor = Preprocessor(features, scale=False).fit(train)
    x_train = preprocessor.transform(train)
    weight = _scale_pos_weight(train["label"].to_numpy(), params["model"]["weighting"])
    model = build_estimator(kind, weight)
    started = time.perf_counter()
    model.fit(x_train, train["label"].to_numpy())
    elapsed = time.perf_counter() - started
    return candidate_bundle(kind, model, preprocessor, valid, elapsed)


def candidate_bundle(kind: str, model, preprocessor: Preprocessor, valid: pd.DataFrame, elapsed: float) -> dict:
    """Mesure la validation, calibre le seuil et regroupe les objets du candidat."""
    scores = model.predict_proba(preprocessor.transform(valid))[:, 1]
    k = require_budget()
    scored = valid[["tx_id", "ts", "label"]].copy()
    scored["risk_score"] = scores
    threshold, mean_alerts = choose_threshold_for_budget(scores, valid["ts"], k)
    metrics = {
        "valid_recall_at_k": recall_at_k_per_day(scored, "risk_score", k),
        "valid_precision_at_k": precision_at_k_per_day(scored, "risk_score", k),
        "valid_max_recall_at_k": max_recall_at_k(scored, k),
        "valid_pr_auc": pr_auc(valid["label"].to_numpy(), scores),
        "valid_roc_auc": roc_auc(valid["label"].to_numpy(), scores),
        "threshold": threshold,
        "valid_mean_alerts": mean_alerts,
        "train_seconds": elapsed,
    }
    return {
        "model_type": kind,
        "model": model,
        "preprocessor": preprocessor,
        "features": list(preprocessor.feature_names),
        "metrics": metrics,
    }


def save_candidate(bundle: dict, run_id: str | None = None) -> Path:
    out = ROOT / "models" / "candidate"
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle["model"], out / "model.joblib")
    joblib.dump(bundle["preprocessor"], out / "preprocessor.joblib")
    (out / "feature_schema.json").write_text(
        json.dumps(
            {
                "features": bundle["features"],
                "categorical": categorical_features(),
                "model_type": bundle["model_type"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (out / "threshold.json").write_text(
        json.dumps(
            {
                "threshold": bundle["metrics"]["threshold"],
                "valid_mean_alerts": bundle["metrics"]["valid_mean_alerts"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (out / "valid_metrics.json").write_text(json.dumps(bundle["metrics"], indent=2), encoding="utf-8")
    if run_id:
        (out / "run_id.txt").write_text(run_id, encoding="utf-8")
    return out


def train_logreg_full(train: pd.DataFrame, valid: pd.DataFrame) -> dict:
    """Régression logistique sur toutes les features, référence de comparaison."""
    from sklearn.linear_model import LogisticRegression

    params = load_params()
    features = all_feature_names()
    preprocessor = Preprocessor(features, scale=True).fit(train)
    model = LogisticRegression(
        C=float(params["model"]["logreg"]["C"]),
        max_iter=int(params["model"]["logreg"]["max_iter"]),
        class_weight=params["model"]["logreg"]["class_weight"],
        random_state=int(params["model"]["seed"]),
    )
    model.fit(preprocessor.transform(train), train["label"].to_numpy())
    scores = model.predict_proba(preprocessor.transform(valid))[:, 1]
    scored = valid[["tx_id", "ts", "label"]].copy()
    scored["risk_score"] = scores
    k = require_budget()
    metrics = {
        "valid_recall_at_k": recall_at_k_per_day(scored, "risk_score", k),
        "valid_pr_auc": pr_auc(valid["label"].to_numpy(), scores),
    }
    out = ROOT / "models" / "logreg_full"
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "preprocessor": preprocessor}, out / "model.joblib")
    (out / "valid_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def _register_candidate(run_id: str) -> str | None:
    """Enregistre le candidat et pose l'alias challenger si le registre est disponible."""
    params = load_params()["mlflow"]
    try:
        model_uri = f"runs:/{run_id}/model"
        result = mlflow.register_model(model_uri, params["registered_model"])
        version = str(result.version)
        from aml.models.registry import set_alias

        set_alias(version, "challenger")
        return version
    except Exception as exc:
        LOGGER.warning("Enregistrement MLflow impossible : %s", exc)
        return None


def log_candidate(bundle: dict, valid: pd.DataFrame) -> str | None:
    """Journalise le candidat dans MLflow, l'écrit sur disque et l'enregistre comme challenger."""
    params = load_params()
    mlf = params["mlflow"]
    kind = bundle["model_type"]
    (ROOT / "mlflow" / "artifacts").mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(mlf["tracking_uri"])
    mlflow.set_experiment(mlf["experiment"])
    prefix = "xgb" if kind == "xgboost" else "lgbm"
    flavor = mlflow.xgboost if kind == "xgboost" else mlflow.lightgbm
    with mlflow.start_run(run_name=f"{kind}-main") as run:
        mlflow.log_params({"model": kind, **{f"{prefix}_{k}": v for k, v in params["model"][kind].items()}})
        mlflow.log_metrics({k: float(v) for k, v in bundle["metrics"].items() if isinstance(v, (int, float))})
        mlflow.set_tags(lineage_tags())
        signature = mlflow.models.infer_signature(
            bundle["preprocessor"].transform(valid.head(5)),
            bundle["model"].predict_proba(bundle["preprocessor"].transform(valid.head(5)))[:, 1],
        )
        flavor.log_model(bundle["model"], artifact_path="model", signature=signature)
        save_candidate(bundle, run.info.run_id)
        mlflow.log_artifact(str(ROOT / "models" / "candidate" / "threshold.json"))
        version = _register_candidate(run.info.run_id)
        if version:
            (ROOT / "models" / "candidate" / "registry_version.txt").write_text(version, encoding="utf-8")
    return version


def main() -> None:
    setup_logging()
    train = pd.read_parquet(ROOT / "data" / "processed" / "train.parquet")
    valid = pd.read_parquet(ROOT / "data" / "processed" / "valid.parquet")
    train_logreg_full(train, valid)
    bundle = train_main_model(train, valid)
    log_candidate(bundle, valid)
    LOGGER.info("Candidat entraîné, valid PR-AUC=%.4f", bundle["metrics"]["valid_pr_auc"])


if __name__ == "__main__":
    main()
