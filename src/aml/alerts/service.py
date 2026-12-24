"""Règle d'alerte opérationnelle (D4)."""

from __future__ import annotations

import pandas as pd


def select_daily_alerts(scored: pd.DataFrame, threshold: float, k: int) -> tuple[pd.DataFrame, dict]:
    """Garde les scores >= seuil, trie, puis plafonne à K."""
    above = scored.loc[scored["risk_score"] >= threshold].copy()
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
