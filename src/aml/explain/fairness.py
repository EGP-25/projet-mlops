"""Écart entre groupes opérationnels, sans attribut personnel."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from aml.config import load_params
from aml.paths import ROOT


def _top_currencies(train: pd.DataFrame, top_n: int) -> set[str]:
    counts = train["currency_paid"].astype(str).value_counts()
    return set(counts.head(top_n).index.tolist())


def _big_banks(train: pd.DataFrame, quantile: float) -> set[str]:
    counts = train["src_bank"].astype(str).value_counts()
    if counts.empty:
        return set()
    cutoff = float(counts.quantile(quantile))
    return set(counts.loc[counts >= cutoff].index.astype(str))


def group_frame(frame: pd.DataFrame, train: pd.DataFrame) -> pd.DataFrame:
    """Ajoute les groupes opérationnels calculés sur le train."""
    params = load_params()["fairness"]
    out = frame.copy()
    currencies = _top_currencies(train, int(params["top_currencies"]))
    banks = _big_banks(train, float(params["big_bank_quantile"]))
    out["group_format"] = out["payment_format"].astype(str)
    paid = out["currency_paid"].astype(str)
    out["group_currency"] = paid.where(paid.isin(currencies), "autres")
    out["group_bank"] = out["src_bank"].astype(str).map(lambda bank: "grande" if bank in banks else "autres")
    return out


def disparity_report(scored: pd.DataFrame, train: pd.DataFrame, threshold: float) -> dict:
    """Calcule le taux d'alerte et le rappel par groupe."""
    from fairlearn.metrics import MetricFrame, selection_rate

    grouped = group_frame(scored, train)
    y_true = grouped["label"].to_numpy()
    y_pred = (grouped["risk_score"] >= threshold).astype(int).to_numpy()

    def recall(y, yhat):
        positives = y == 1
        if positives.sum() == 0:
            return float("nan")
        return float(((yhat == 1) & positives).sum() / positives.sum())

    report: dict = {"threshold": threshold, "groups": {}}
    for column in ("group_format", "group_currency", "group_bank"):
        frame = MetricFrame(
            metrics={"selection_rate": selection_rate, "recall": recall},
            y_true=y_true,
            y_pred=y_pred,
            sensitive_features=grouped[column],
        )
        by_group = frame.by_group.fillna(0.0)
        report["groups"][column] = {
            "by_group": by_group.to_dict(),
            "selection_rate_difference": float(frame.difference()["selection_rate"]),
            "selection_rate_ratio": float(frame.ratio()["selection_rate"]),
            "recall_difference": float(frame.difference()["recall"]),
            "recall_ratio": float(frame.ratio()["recall"]),
        }
    report["limit"] = "Données synthétiques sans attribut sensible réel : l'écart mesuré est opérationnel."
    return report


def write_fairness(scored: pd.DataFrame, train: pd.DataFrame, threshold: float, path: Path | None = None) -> dict:
    report = disparity_report(scored, train, threshold)
    target = path or (ROOT / "reports" / "fairness.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report
