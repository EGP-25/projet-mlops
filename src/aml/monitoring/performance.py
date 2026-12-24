"""Performance différée, une fois les labels connus."""

from __future__ import annotations

import pandas as pd

from aml.models.metrics import recall_at_k_per_day


def delayed_recall(scored: pd.DataFrame, k: int) -> float:
    """Calcule recall_at_k sur les jours dont les labels sont disponibles."""
    return recall_at_k_per_day(scored, "risk_score", k)
