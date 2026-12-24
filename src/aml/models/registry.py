"""Accès au registre MLflow par alias."""

from __future__ import annotations

import mlflow
from mlflow.tracking import MlflowClient

from aml.config import load_params


def client() -> MlflowClient:
    params = load_params()["mlflow"]
    mlflow.set_tracking_uri(params["tracking_uri"])
    return MlflowClient()


def set_alias(version: str, alias: str) -> None:
    params = load_params()["mlflow"]
    client().set_registered_model_alias(params["registered_model"], alias, version)


def champion_version() -> str | None:
    params = load_params()["mlflow"]
    try:
        model = client().get_model_version_by_alias(params["registered_model"], "champion")
    except Exception:
        return None
    return str(model.version)


def champion_valid_recall() -> float | None:
    """Lit le rappel valid du champion courant, s'il est journalisé."""
    version = champion_version()
    if version is None:
        return None
    params = load_params()["mlflow"]
    try:
        model = client().get_model_version(params["registered_model"], version)
        run = client().get_run(model.run_id)
        value = run.data.metrics.get("valid_recall_at_k")
    except Exception:
        return None
    return float(value) if value is not None else None
