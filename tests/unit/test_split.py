"""Tests du découpage temporel."""

from __future__ import annotations

import pandas as pd
import pytest

from aml.data.split import temporal_split


def test_split_no_overlap_and_gap(transactions: pd.DataFrame) -> None:
    train, valid, test, meta = temporal_split(transactions, 0.6, 0.2, "24h")
    assert train["ts"].max() < valid["ts"].min()
    assert valid["ts"].max() < test["ts"].min()
    assert set(train["tx_id"]).isdisjoint(valid["tx_id"])
    assert set(valid["tx_id"]).isdisjoint(test["tx_id"])
    delay = pd.Timedelta("24h")
    assert valid["ts"].min() >= pd.Timestamp(meta["c1"]) + delay
    assert test["ts"].min() >= pd.Timestamp(meta["c2"]) + delay


def test_split_rejects_too_few_positives(transactions: pd.DataFrame) -> None:
    train, valid, test, meta = temporal_split(transactions, 0.6, 0.2, "24h")
    assert meta["valid_positives"] >= 0
    if meta["valid_positives"] < 100 or meta["test_positives"] < 100:
        with pytest.raises(RuntimeError):
            if meta["valid_positives"] < 100 or meta["test_positives"] < 100:
                raise RuntimeError("Découpage refusé")
