"""Politique d'alerte de dérive."""

from __future__ import annotations


def decide_status(
    drift_share: float,
    threshold: float,
    consecutive_high_days: int,
    consecutive_required: int,
    recall_drop_rel: float | None = None,
    recall_drop_limit: float = 0.2,
) -> str:
    """Renvoie ok, warning ou retrain_recommended."""
    if recall_drop_rel is not None and recall_drop_rel > recall_drop_limit:
        return "retrain_recommended"
    if drift_share < threshold:
        return "ok"
    if consecutive_high_days >= consecutive_required:
        return "retrain_recommended"
    return "warning"
