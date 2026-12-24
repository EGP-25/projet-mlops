"""Classement des alertes : mode officiel et mode expérimental par score brut."""

from __future__ import annotations

OFFICIAL_RANKING = "official"
RAW_SCORE_RANKING = "raw_score"
RANKING_METHODS = (OFFICIAL_RANKING, RAW_SCORE_RANKING)
RANKING_LABELS = {
    OFFICIAL_RANKING: "Classement officiel",
    RAW_SCORE_RANKING: "Classement expérimental",
}


def require_ranking_method(value: str | None) -> str:
    """Valide la méthode de classement. Le défaut reste le classement officiel."""
    method = OFFICIAL_RANKING if value is None or str(value).strip() == "" else str(value).strip()
    if method not in RANKING_METHODS:
        raise ValueError(f"Méthode de classement inconnue : {method}")
    return method


def ranking_label(method: str) -> str:
    return RANKING_LABELS[require_ranking_method(method)]


def ranking_score_of(risk_score: float, raw_score: float | None, method: str) -> float:
    """Score utilisé pour ordonner. Le score brut n'est pas une probabilité."""
    resolved = require_ranking_method(method)
    if resolved == RAW_SCORE_RANKING and raw_score is not None:
        return float(raw_score)
    return float(risk_score)


def attach_ranking(row: dict, method: str) -> dict:
    """Ajoute le score et la méthode de classement courants, sans toucher risk_score."""
    item = dict(row)
    raw = item.get("raw_score")
    raw_value = None if raw is None else float(raw)
    resolved = require_ranking_method(method)
    item["raw_score"] = raw_value
    item["ranking_method"] = resolved
    item["ranking_score"] = ranking_score_of(float(item["risk_score"]), raw_value, resolved)
    item["ranking_label"] = ranking_label(resolved)
    return item
