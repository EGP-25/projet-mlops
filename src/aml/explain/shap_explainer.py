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
    values, _method = shap_values_with_method(model, matrix)
    return values


def _fallback_values(model, matrix: pd.DataFrame) -> np.ndarray:
    """Repli historique : importance du modèle multipliée par l'écart à la médiane."""
    if hasattr(model, "feature_importances_"):
        weights = np.asarray(model.feature_importances_, dtype="float64")
    else:
        weights = np.ones(matrix.shape[1], dtype="float64")
    centered = matrix.to_numpy(dtype="float64") - np.nanmedian(matrix.to_numpy(dtype="float64"), axis=0)
    return centered * weights


def shap_values_with_method(model, matrix: pd.DataFrame) -> tuple[np.ndarray, str]:
    """Renvoie les contributions et la méthode réellement utilisée."""
    if matrix is None:
        return np.zeros((0, 0)), "shap"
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
        values = explainer.shap_values(matrix, check_additivity=False)
        return positive_class_shap(values), "shap"
    except Exception:
        return _fallback_values(model, matrix), "fallback"


def shap_base_value(model) -> float | None:
    """Valeur de base SHAP de la classe positive, si l'explicateur est disponible."""
    explainer = _EXPLAINERS.get(id(model))
    if explainer is None:
        try:
            import shap

            explainer = shap.TreeExplainer(model)
            _EXPLAINERS[id(model)] = explainer
        except Exception:
            return None
    expected = getattr(explainer, "expected_value", None)
    if expected is None:
        return None
    if isinstance(expected, (list, tuple)):
        array = np.asarray(expected, dtype="float64").ravel()
        if array.size == 0:
            return None
        return float(array[1] if array.size > 1 else array[0])
    array = np.asarray(expected, dtype="float64").ravel()
    if array.size == 0:
        return None
    return float(array[1] if array.size > 1 else array[0])


def _json_value(value):
    """Convertit une valeur de feature vers un type JSON stable."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (np.floating, float)):
        numeric = float(value)
        return numeric if np.isfinite(numeric) else None
    if isinstance(value, (np.integer, int)):
        return int(value)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if pd.isna(value):
        return None
    return str(value)


def ranked_contributions(feature_names: list[str], row: pd.Series, shap_row: np.ndarray) -> list[dict]:
    """Classe toutes les contributions par valeur absolue, positives et négatives."""
    if len(feature_names) != len(shap_row):
        raise ValueError("Le nombre de contributions ne correspond pas aux features.")
    templates = load_templates()
    contributions = []
    for name, shap_value in zip(feature_names, shap_row, strict=True):
        value = row[name] if name in row else None
        stored = _json_value(value)
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            numeric = float("nan")
        shap_number = float(shap_value)
        if shap_number > 0:
            direction = "positive"
        elif shap_number < 0:
            direction = "negative"
        else:
            direction = "neutral"
        text = None
        try:
            text = render_reason(name, numeric if np.isfinite(numeric) else 0.0, templates)
        except KeyError:
            text = None
        contributions.append(
            {
                "feature": name,
                "value": stored,
                "shap": shap_number,
                "direction": direction,
                "text": text,
            }
        )
    contributions.sort(key=lambda item: abs(item["shap"]), reverse=True)
    return contributions
