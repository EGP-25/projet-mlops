"""Tests des métriques à K."""

from __future__ import annotations

import pandas as pd
import pytest

from aml.models.metrics import (
    choose_threshold_for_budget,
    circuit_recall_at_k,
    max_recall_at_k,
    precision_at_k_per_day,
    recall_at_k_per_day,
)


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "tx_id": [1, 2, 3, 4, 5, 6],
            "ts": pd.to_datetime(
                [
                    "2022-09-01 10:00",
                    "2022-09-01 11:00",
                    "2022-09-01 12:00",
                    "2022-09-02 10:00",
                    "2022-09-02 11:00",
                    "2022-09-02 12:00",
                ]
            ),
            "label": [1, 0, 1, 0, 1, 0],
            "risk_score": [0.9, 0.8, 0.1, 0.7, 0.6, 0.6],
        }
    )


def test_recall_precision_and_ceiling() -> None:
    frame = _frame()
    assert recall_at_k_per_day(frame, "risk_score", 1) == pytest.approx(1 / 3)
    assert precision_at_k_per_day(frame, "risk_score", 1) == pytest.approx(0.5)
    assert max_recall_at_k(frame, 1) == pytest.approx(2 / 3)


def test_k_larger_than_day_and_ties() -> None:
    frame = _frame()
    assert recall_at_k_per_day(frame, "risk_score", 10) == pytest.approx(1.0)
    tied = frame.copy()
    tied["risk_score"] = 0.5
    # Départage par tx_id croissant : le premier de chaque jour est retenu.
    assert recall_at_k_per_day(tied, "risk_score", 1) == pytest.approx(1 / 3)


def test_day_without_positive_and_no_positive_error() -> None:
    frame = _frame()
    extra = pd.DataFrame(
        {
            "tx_id": [7],
            "ts": pd.to_datetime(["2022-09-03 09:00"]),
            "label": [0],
            "risk_score": [0.99],
        }
    )
    mixed = pd.concat([frame, extra], ignore_index=True)
    assert recall_at_k_per_day(mixed, "risk_score", 1) == pytest.approx(1 / 3)
    empty_pos = frame.copy()
    empty_pos["label"] = 0
    with pytest.raises(ValueError):
        recall_at_k_per_day(empty_pos, "risk_score", 1)


def test_circuit_across_days_and_threshold() -> None:
    frame = _frame()
    circuits = pd.DataFrame({"circuit_id": [1, 1, 2], "tx_id": [1, 5, 2]})
    assert circuit_recall_at_k(frame, circuits, "risk_score", 1) == pytest.approx(0.5)
    threshold, mean_alerts = choose_threshold_for_budget(frame["risk_score"].to_numpy(), frame["ts"], k=1)
    assert mean_alerts <= 1.0 + 1e-9
    assert threshold >= 0.6
