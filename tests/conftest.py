"""Fixtures de données synthétiques reproductibles."""

from __future__ import annotations

import pandas as pd
import pytest

from aml.features.builder import build_features


def make_transactions(n_days: int = 10, per_day: int = 30, seed: int = 42) -> pd.DataFrame:
    """Petit jeu chronologique avec quelques positifs et une boucle."""
    rows = []
    accounts = [f"A{i}" for i in range(8)]
    start = pd.Timestamp("2022-09-01 00:10")
    tx_id = 0
    for day in range(n_days):
        for step in range(per_day):
            src = accounts[(day + step) % len(accounts)]
            dst = accounts[(day + step + 1) % len(accounts)]
            label = 1 if step == 0 and day % 2 == 0 else 0
            amount = 100.0 + step + (500.0 if label else 0.0)
            rows.append(
                {
                    "tx_id": tx_id,
                    "ts": start + pd.Timedelta(days=day, minutes=15 * step),
                    "src_bank": "10" if src < "A4" else "20",
                    "src_account": src,
                    "dst_bank": "10" if dst < "A4" else "20",
                    "dst_account": dst,
                    "amount_received": amount if step != 3 else 0.0,
                    "amount_paid": amount,
                    "currency_received": "US Dollar",
                    "currency_paid": "Euro" if step % 5 == 0 else "US Dollar",
                    "payment_format": "ACH" if step % 2 == 0 else "Wire",
                    "label": label,
                }
            )
            tx_id += 1
    # Deux transactions simultanées sur le même compte, et une boucle le dernier jour.
    tie = start + pd.Timedelta(days=n_days - 1, hours=20)
    for src, dst, label in (("A0", "A1", 1), ("A0", "A2", 0), ("A1", "A2", 1), ("A2", "A0", 1)):
        rows.append(
            {
                "tx_id": tx_id,
                "ts": tie,
                "src_bank": "10",
                "src_account": src,
                "dst_bank": "10",
                "dst_account": dst,
                "amount_received": 2500.0,
                "amount_paid": 2500.0,
                "currency_received": "US Dollar",
                "currency_paid": "US Dollar",
                "payment_format": "Wire",
                "label": label,
            }
        )
        tx_id += 1
    frame = pd.DataFrame(rows).sort_values(["ts", "tx_id"], kind="mergesort").reset_index(drop=True)
    frame["tx_id"] = frame.index.astype("int64")
    return frame


@pytest.fixture
def transactions() -> pd.DataFrame:
    return make_transactions()


@pytest.fixture
def features(transactions: pd.DataFrame) -> pd.DataFrame:
    return build_features(transactions, include_history=True)
