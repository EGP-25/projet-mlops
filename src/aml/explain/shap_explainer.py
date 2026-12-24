"""Explications SHAP locales, avec repli si SHAP est indisponible."""

from __future__ import annotations

import numpy as np
import pandas as pd

from aml.explain.reasons import load_templates, render_reason


def positive_class_shap(values) -> np.ndarray:
    """Normalise la sortie SHAP binaire vers la contribution de la classe positive."""
    if isinstance(values, list):
        array = np.asarray(values[1] if len(values) > 1 else values[0])
    else:
        array = np.asarray(values)
        if array.ndim == 3:
            array = array[:, :, 1]
    return array


def top_reasons(feature_names: list[str], row: pd.Series, shap_row: np.ndarray, k: int = 3) -> list[dict]:
    """Renvoie les k features qui augmentent le plus le risque."""
    contributions = []
    templates = load_templates()
    for name, shap_value in zip(feature_names, shap_row, strict=True):
        if float(shap_value) <= 0:
            continue
        value = row[name] if name in row else None
        if value is not None and pd.isna(value):
            value = None
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            numeric = float("nan")
        stored = value
        if isinstance(value, (np.floating, float)) and value is not None:
            stored = numeric
        contributions.append(
            {
                "feature": name,
                "value": stored,
                "shap": float(shap_value),
                "text": render_reason(name, numeric if np.isfinite(numeric) else 0.0, templates),
            }
        )
    contributions.sort(key=lambda item: item["shap"], reverse=True)
    return contributions[:k]


_EXPLAINERS: dict[int, object] = {}


def warm_explainer(model) -> None:
    """Prépare l'explicateur une fois, au chargement du modèle."""
    try:
        import shap

        key = id(model)
        if key not in _EXPLAINERS:
            _EXPLAINERS[key] = shap.TreeExplainer(model)
    except Exception:
        return


def explain_matrix(model, matrix: pd.DataFrame) -> np.ndarray:
    """Calcule les contributions SHAP, ou un repli par importance * écart."""
    try:
        import warnings

        import shap

        warnings.filterwarnings(
            "ignore",
            message="LightGBM binary classifier with TreeExplainer shap values output has changed to a list of ndarray",
        )
        key = id(model)
        explainer = _EXPLAINERS.get(key)
        if explainer is None:
            explainer = shap.TreeExplainer(model)
            _EXPLAINERS[key] = explainer
        if matrix is None:
            return np.zeros((0, 0))
        values = explainer.shap_values(matrix, check_additivity=False)
        return positive_class_shap(values)
    except Exception:
        if hasattr(model, "feature_importances_"):
            weights = np.asarray(model.feature_importances_, dtype="float64")
        else:
            weights = np.ones(matrix.shape[1], dtype="float64")
        centered = matrix.to_numpy(dtype="float64") - np.nanmedian(matrix.to_numpy(dtype="float64"), axis=0)
        return centered * weights
