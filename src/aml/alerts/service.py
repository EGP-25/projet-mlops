"""Règle d'alerte opérationnelle (D4)."""

from __future__ import annotations

import pandas as pd

from aml.alerts.ranking import OFFICIAL_RANKING, RAW_SCORE_RANKING, require_ranking_method


def select_daily_alerts(
    scored: pd.DataFrame,
    threshold: float,
    k: int,
    ranking_method: str = OFFICIAL_RANKING,
) -> tuple[pd.DataFrame, dict]:
    """Garde les scores >= seuil, trie, puis plafonne à K.

    Le seuil reste appliqué au score historique ``risk_score``.
    Le mode expérimental ne change que l'ordre, par score brut décroissant puis ``tx_id``.
    """
    method = require_ranking_method(ranking_method)
    above = scored.loc[scored["risk_score"] >= threshold].copy()
    if method == RAW_SCORE_RANKING:
        if "raw_score" not in above.columns:
            raise RuntimeError("raw_score manquant pour le classement expérimental.")
        above = above.sort_values(["raw_score", "tx_id"], ascending=[False, True], kind="mergesort")
    else:
        above = above.sort_values(["risk_score", "tx_id"], ascending=[False, True], kind="mergesort")
    selected = above.head(int(k)).copy()
    summary = {
        "n_scored": int(len(scored)),
        "n_above_threshold": int(len(above)),
        "n_alerts": int(len(selected)),
        "n_overflow": int(max(len(above) - len(selected), 0)),
    }
    return selected, summary


def is_alert(score: float, threshold: float) -> bool:
    """Règle API : une ligne isolée, sans plafond quotidien."""
    return float(score) >= float(threshold)
