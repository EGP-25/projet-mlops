"""Historique de compte strictement antérieur à l'alerte."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from aml.explain.account_context import account_context_before, clear_account_context_cache, load_alert_transfer


def _transactions() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "tx_id": [1, 2, 3, 4, 5],
            "ts": pd.to_datetime(
                [
                    "2022-09-09 10:00:00",
                    "2022-09-10 08:00:00",
                    "2022-09-10 11:00:00",
                    "2022-09-10 11:00:00",
                    "2022-09-10 12:00:00",
                ]
            ),
            "src_account": ["A", "A", "A", "B", "A"],
            "dst_account": ["B", "C", "D", "A", "E"],
            "amount_paid": [10.0, 20.0, 40.0, 15.0, 99.0],
            "payment_format": ["ACH", "Wire", "ACH", "ACH", "Wire"],
            "currency_paid": ["USD", "USD", "USD", "USD", "USD"],
        }
    )


def test_history_excludes_same_timestamp_and_future_transfers(tmp_path: Path) -> None:
    path = tmp_path / "transactions.parquet"
    _transactions().to_parquet(path, index=False)
    clear_account_context_cache()
    transfer = load_alert_transfer(path, 3)
    assert transfer is not None
    context = account_context_before("A", transfer["ts"], transfer["amount_paid"], path)
    assert context["available"] is True
    assert context["strictly_before"] is True
    assert context["n_prior_transfers"] == 2
    assert context["outgoing"]["n"] == 2
    assert context["outgoing"]["total"] == 30.0
    assert context["incoming"]["n"] == 0
    assert context["unusual_vs_history"]["current_amount"] == 40.0
    assert context["unusual_vs_history"]["ratio_to_mean"] == 40.0 / 15.0


def test_history_unavailable_without_transactions_file(tmp_path: Path) -> None:
    missing = tmp_path / "absent.parquet"
    context = account_context_before("A", pd.Timestamp("2022-09-10 11:00:00"), 40.0, missing)
    assert context["available"] is False
    assert context["strictly_before"] is True
