"""Source unique des noms de features."""

from __future__ import annotations

from aml.config import load_params

TX_NUMERIC = [
    "log_amount_paid",
    "amount_ratio",
    "is_cross_currency",
    "is_same_bank",
    "is_self_transfer",
    "hour",
    "dayofweek",
]
TX_CATEGORICAL = ["payment_format", "currency_paid"]
TX_FEATURES = TX_NUMERIC + TX_CATEGORICAL

WINDOW_STATS = ["n_out", "sum_out", "n_in", "sum_in"]
GRAPH_NODE_STATS = ["g_out_deg", "g_in_deg", "g_out_flow", "g_in_flow", "g_in_cycle", "g_n_cycles"]


def window_feature_names(windows: list[str] | None = None) -> list[str]:
    """Noms des features de fenêtres, dans un ordre stable."""
    wins = windows if windows is not None else list(load_params()["features"]["windows"])
    names: list[str] = []
    for window in wins:
        for side in ("src", "dst"):
            for stat in WINDOW_STATS:
                names.append(f"{side}_{stat}_{window}")
        names.append(f"src_pass_through_{window}")
    names.append("src_secs_since_last_in")
    return names


def graph_feature_names() -> list[str]:
    """Noms des features de graphe."""
    names: list[str] = []
    for side in ("src", "dst"):
        for stat in GRAPH_NODE_STATS:
            names.append(f"{side}_{stat}")
    names.append("pair_seen_before")
    return names


def all_feature_names(windows: list[str] | None = None) -> list[str]:
    """Liste ordonnée de toutes les features du modèle."""
    return TX_FEATURES + window_feature_names(windows) + graph_feature_names()


def categorical_features() -> list[str]:
    """Features catégorielles laissées en chaînes jusqu'à l'étape train."""
    return list(TX_CATEGORICAL)
