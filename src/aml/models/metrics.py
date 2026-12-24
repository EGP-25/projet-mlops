"""Métriques d'évaluation, toujours sur la distribution réelle."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score


def _day_groups(frame: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(frame["ts"]).dt.floor("D")


def _ranked(frame: pd.DataFrame, score_col: str) -> pd.DataFrame:
    ranked = frame.copy()
    ranked["_day"] = _day_groups(ranked)
    ranked = ranked.sort_values(["_day", score_col, "tx_id"], ascending=[True, False, True], kind="mergesort")
    return ranked


def recall_at_k_per_day(frame: pd.DataFrame, score_col: str, k: int) -> float:
    """Rappel@K micro : somme des TP / somme des positifs. Un jour sans positif contribue 0."""
    ranked = _ranked(frame, score_col)
    tp_sum = 0
    pos_sum = 0
    for _, group in ranked.groupby("_day", sort=True):
        positives = int(group["label"].sum())
        alerts = min(int(k), len(group))
        tp_sum += int(group.iloc[:alerts]["label"].sum())
        pos_sum += positives
    if pos_sum == 0:
        raise ValueError("recall_at_k impossible : aucun positif dans le jeu.")
    return tp_sum / pos_sum


def precision_at_k_per_day(frame: pd.DataFrame, score_col: str, k: int) -> float:
    """Précision@K : somme des TP / somme des alertes du jour (min(K, n_day))."""
    ranked = _ranked(frame, score_col)
    tp_sum = 0
    alert_sum = 0
    for _, group in ranked.groupby("_day", sort=True):
        alerts = min(int(k), len(group))
        tp_sum += int(group.iloc[:alerts]["label"].sum())
        alert_sum += alerts
    if alert_sum == 0:
        raise ValueError("precision_at_k impossible : aucune alerte.")
    return tp_sum / alert_sum


def max_recall_at_k(frame: pd.DataFrame, k: int) -> float:
    """Plafond atteignable de recall_at_k."""
    days = _day_groups(frame)
    pos_sum = 0
    hit_sum = 0
    for _, group in frame.groupby(days, sort=True):
        positives = int(group["label"].sum())
        pos_sum += positives
        hit_sum += min(int(k), positives)
    if pos_sum == 0:
        raise ValueError("max_recall_at_k impossible : aucun positif.")
    return hit_sum / pos_sum


def daily_recall_mean(frame: pd.DataFrame, score_col: str, k: int) -> float:
    """Moyenne des rappels journaliers sur les jours avec au moins un positif."""
    ranked = _ranked(frame, score_col)
    values = []
    for _, group in ranked.groupby("_day", sort=True):
        positives = int(group["label"].sum())
        if positives < 1:
            continue
        alerts = min(int(k), len(group))
        values.append(int(group.iloc[:alerts]["label"].sum()) / positives)
    if not values:
        raise ValueError("daily_recall_mean impossible : aucun jour positif.")
    return float(np.mean(values))


def pr_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    return float(average_precision_score(y_true, scores))


def roc_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    if len(np.unique(y_true)) < 2:
        return float("nan")
    return float(roc_auc_score(y_true, scores))


def circuit_recall_at_k(frame: pd.DataFrame, circuits: pd.DataFrame, score_col: str, k: int) -> float:
    """Part des circuits dont au moins une transaction est dans le top K de son jour."""
    if circuits.empty:
        return float("nan")
    ranked = _ranked(frame, score_col)
    top_ids: set[int] = set()
    for _, group in ranked.groupby("_day", sort=True):
        alerts = min(int(k), len(group))
        top_ids.update(int(tx) for tx in group.iloc[:alerts]["tx_id"].tolist())
    matched = circuits.dropna(subset=["tx_id"])
    if matched.empty:
        return float("nan")
    hit = 0
    total = 0
    known = set(int(tx) for tx in frame["tx_id"].tolist())
    for _, group in matched.groupby("circuit_id"):
        ids = [int(tx) for tx in group["tx_id"].tolist() if int(tx) in known]
        if not ids:
            continue
        total += 1
        if any(tx in top_ids for tx in ids):
            hit += 1
    if total == 0:
        return float("nan")
    return hit / total


def choose_threshold_for_budget(scores: np.ndarray, timestamps: pd.Series, k: int) -> tuple[float, float]:
    """Plus petit seuil tel que le nombre moyen quotidien de scores >= seuil soit <= K."""
    frame = pd.DataFrame({"score": scores, "day": pd.to_datetime(timestamps).dt.floor("D")})
    if frame.empty:
        raise ValueError("Impossible de calibrer un seuil sur un jeu vide.")
    candidates = np.unique(frame["score"].to_numpy())
    candidates = np.sort(candidates)[::-1]
    best_threshold = float(candidates[-1]) if len(candidates) else 0.5
    best_mean = float("inf")
    n_days = frame["day"].nunique()
    for threshold in candidates:
        daily = frame.loc[frame["score"] >= threshold].groupby("day").size()
        mean_alerts = float(daily.sum() / n_days)
        if mean_alerts <= k:
            best_threshold = float(threshold)
            best_mean = mean_alerts
        else:
            break
    if best_mean == float("inf"):
        # Même le score max produit plus de K alertes/jour : on prend le max.
        best_threshold = float(candidates[0])
        daily = frame.loc[frame["score"] >= best_threshold].groupby("day").size()
        best_mean = float(daily.sum() / n_days)
    return best_threshold, best_mean
