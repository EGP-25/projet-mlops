"""Assemblage de l'explication d'une alerte, sans modifier le scoring quotidien."""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from threading import Lock

import pandas as pd

from aml.explain.account_context import (
    account_context_before,
    clear_account_context_cache,
    load_alert_transfer,
    load_feature_row,
)
from aml.explain.neighborhood import transactions_path
from aml.explain.shap_explainer import ranked_contributions, shap_base_value, shap_values_with_method
from aml.privacy.masking import mask_account
from aml.serving.model_store import ModelStore, directory_for_version, raw_score_vector
from aml.serving.settings import model_dir

DISCLAIMER = (
    "Les contributions SHAP expliquent le score brut du modèle. "
    "Elles n'expliquent pas risk_score, ne sont pas une probabilité, "
    "et ne constituent pas une preuve de blanchiment."
)
FALLBACK_MESSAGE = (
    "L'explication complète n'est pas disponible. "
    "Les motifs enregistrés restent affichés à titre de secours."
)

_CACHE: OrderedDict[tuple[str, str, int], dict] = OrderedDict()
_CACHE_LOCK = Lock()
_CACHE_SIZE = 128
_STORE = ModelStore()


def _cache_key(alert: dict) -> tuple[str, str, int]:
    return (str(model_dir()), str(alert.get("model_version") or ""), int(alert["tx_id"]))


def _cache_get(key: tuple[str, str, int]) -> dict | None:
    with _CACHE_LOCK:
        payload = _CACHE.get(key)
        if payload is None:
            return None
        _CACHE.move_to_end(key)
        cloned = json.loads(json.dumps(payload))
        cloned["cached"] = True
        return cloned


def _cache_put(key: tuple[str, str, int], payload: dict) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = json.loads(json.dumps(payload))
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)


def clear_explanation_cache() -> None:
    """Vide le cache d'explication. Utile pour les tests."""
    with _CACHE_LOCK:
        _CACHE.clear()
    clear_account_context_cache()


def _store(version: str | None = None) -> ModelStore:
    """Charge le modèle qui a produit l'alerte, pour expliquer son propre score."""
    directory = directory_for_version(version)
    if _STORE.directory != directory or not _STORE.ready:
        _STORE.directory = directory
        _STORE.load()
    return _STORE


def _stored_reasons(alert: dict) -> list[dict]:
    raw = alert.get("reasons")
    if isinstance(raw, list):
        return raw
    blob = alert.get("reasons_json", "[]")
    try:
        parsed = json.loads(blob) if isinstance(blob, str) else blob
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _scores_block(alert: dict, recomputed_raw: float | None = None, recomputed_risk: float | None = None) -> dict:
    raw = alert.get("raw_score")
    return {
        "risk_score": float(alert["risk_score"]),
        "raw_score": None if raw is None else float(raw),
        "recomputed_risk_score": recomputed_risk,
        "recomputed_raw_score": recomputed_raw,
        "threshold": float(alert["threshold"]) if alert.get("threshold") is not None else None,
        "note": (
            "risk_score est le score historique issu de predict_proba. "
            "raw_score est le score brut du modèle, avant la sigmoïde. "
            "Les contributions SHAP se lisent contre raw_score, pas contre risk_score."
        ),
    }


def _facts_block(alert: dict, transfer: dict | None, feature_row: pd.Series | None) -> dict:
    src = None
    dst = None
    amount = None
    payment_format = None
    currency = None
    moment = None
    if transfer:
        src = transfer.get("src_account")
        dst = transfer.get("dst_account")
        amount = transfer.get("amount_paid")
        payment_format = transfer.get("payment_format")
        currency = transfer.get("currency_paid")
        moment = pd.Timestamp(transfer["ts"]).isoformat()
    if feature_row is not None:
        if payment_format is None and "payment_format" in feature_row and pd.notna(feature_row["payment_format"]):
            payment_format = str(feature_row["payment_format"])
        if currency is None and "currency_paid" in feature_row and pd.notna(feature_row["currency_paid"]):
            currency = str(feature_row["currency_paid"])
        if moment is None and "ts" in feature_row and pd.notna(feature_row["ts"]):
            moment = pd.Timestamp(feature_row["ts"]).isoformat()
        if src is None and "src_account" in feature_row:
            src = str(feature_row["src_account"])
        if dst is None and "dst_account" in feature_row:
            dst = str(feature_row["dst_account"])
    account = str(alert.get("account_id") or src or "")
    return {
        "alert_id": int(alert["alert_id"]),
        "tx_id": int(alert["tx_id"]),
        "scoring_date": alert.get("scoring_date"),
        "timestamp": moment,
        "amount_paid": amount,
        "payment_format": payment_format,
        "currency_paid": currency,
        "account_id": account or None,
        "account_masked": mask_account(account) if account else None,
        "src_account": src,
        "src_account_masked": mask_account(src) if src else None,
        "dst_account": dst,
        "dst_account_masked": mask_account(dst) if dst else None,
    }


def _unavailable_model(alert: dict, reason: str) -> dict:
    return {
        "available": False,
        "method": None,
        "reason": reason,
        "fallback_message": FALLBACK_MESSAGE,
        "fallback_reasons": _stored_reasons(alert),
        "feature_order": [],
        "base_value": None,
        "sum_contributions": None,
        "reconstructed_raw_score": None,
        "contributions": [],
        "n_positive": 0,
        "n_negative": 0,
        "disclaimer": DISCLAIMER,
        "shap_ms": None,
    }


def _compute_model_explanation(alert: dict, feature_row: pd.Series) -> dict:
    store = _store(str(alert.get("model_version") or ""))
    if not store.ready:
        return _unavailable_model(alert, "Le champion n'est pas chargé. Les motifs enregistrés restent disponibles.")
    features = list(store.schema.get("features") or [])
    if list(store.preprocessor.feature_names) != features:
        return _unavailable_model(
            alert,
            "L'ordre des features ne correspond pas au champion. Le détail complet est indisponible.",
        )
    missing = [name for name in features if name not in feature_row.index]
    frame = pd.DataFrame([feature_row])
    matrix = store.preprocessor.transform(frame)
    if list(matrix.columns) != features:
        return _unavailable_model(alert, "La matrice transformée ne suit pas le schéma du champion.")
    started = time.perf_counter()
    shap_values, method = shap_values_with_method(store.model, matrix)
    shap_ms = (time.perf_counter() - started) * 1000.0
    shap_row = shap_values[0]
    contributions = ranked_contributions(features, feature_row, shap_row)
    base_value = shap_base_value(store.model) if method == "shap" else None
    total = float(sum(item["shap"] for item in contributions))
    reconstructed = None if base_value is None else float(base_value + total)
    raw_now = float(raw_score_vector(store.model, matrix)[0])
    risk_now = float(store.model.predict_proba(matrix)[:, 1][0])
    return {
        "available": True,
        "method": method,
        "reason": (
            None
            if not missing
            else f"Features absentes de la ligne, imputées pour le calcul : {', '.join(missing[:8])}"
        ),
        "fallback_message": None,
        "fallback_reasons": _stored_reasons(alert),
        "feature_order": features,
        "missing_features": missing,
        "base_value": base_value,
        "sum_contributions": total,
        "reconstructed_raw_score": reconstructed,
        "model_raw_score": raw_now,
        "model_risk_score": risk_now,
        "contributions": contributions,
        "n_positive": sum(1 for item in contributions if item["direction"] == "positive"),
        "n_negative": sum(1 for item in contributions if item["direction"] == "negative"),
        "disclaimer": DISCLAIMER,
        "shap_ms": round(shap_ms, 3),
        "scores": {"recomputed_raw_score": raw_now, "recomputed_risk_score": risk_now},
    }


def build_alert_explanation(alert: dict) -> dict:
    """Construit les trois blocs d'explication. Le calcul SHAP est mis en cache par transaction."""
    key = _cache_key(alert)
    cached = _cache_get(key)
    if cached is not None:
        cached["alert_id"] = int(alert["alert_id"])
        cached["scores"] = _scores_block(
            alert,
            cached.get("model", {}).get("model_raw_score"),
            cached.get("model", {}).get("model_risk_score"),
        )
        cached["fallback_reasons"] = _stored_reasons(alert)
        return cached

    transfer = load_alert_transfer(transactions_path(), int(alert["tx_id"]))
    feature_row = load_feature_row(int(alert["tx_id"]))
    facts = _facts_block(alert, transfer, feature_row)

    if feature_row is None:
        model_block = _unavailable_model(
            alert,
            "La transaction est absente du jeu de features. L'explication complète ne peut pas être recalculée.",
        )
    else:
        model_block = _compute_model_explanation(alert, feature_row)

    if transfer is None:
        history = {
            "available": False,
            "reason": (
                "Le virement de l'alerte est introuvable. "
                "L'historique n'est pas reconstruit, afin de ne pas lire de données postérieures."
            ),
            "strictly_before": True,
            "cutoff": facts.get("timestamp"),
        }
    else:
        account = str(transfer.get("src_account") or alert.get("account_id"))
        history = account_context_before(
            account,
            pd.Timestamp(transfer["ts"]),
            transfer.get("amount_paid"),
        )

    payload = {
        "alert_id": int(alert["alert_id"]),
        "tx_id": int(alert["tx_id"]),
        "cached": False,
        "scores": _scores_block(
            alert,
            model_block.get("model_raw_score"),
            model_block.get("model_risk_score"),
        ),
        "facts": facts,
        "model": model_block,
        "history": history,
        "fallback_reasons": _stored_reasons(alert),
        "disclaimer": DISCLAIMER,
    }
    _cache_put(key, payload)
    return payload
