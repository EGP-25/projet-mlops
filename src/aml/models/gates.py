"""Règles de seuil pour la promotion et le contrôle de CI (D10)."""

from __future__ import annotations


def require_threshold(value: float | None, bootstrap: bool = False) -> float | None:
    """Refuse un seuil null, sauf bootstrap explicite."""
    if value is None and not bootstrap:
        raise RuntimeError("seuil non fixé au J1")
    return value


def candidate_accepted(recall: float, threshold: float, champion_recall: float | None, min_gain: float) -> bool:
    """Accepte le candidat s'il atteint le seuil et le gain minimal."""
    if recall < threshold:
        return False
    if champion_recall is None:
        return True
    return (recall - champion_recall) >= min_gain
