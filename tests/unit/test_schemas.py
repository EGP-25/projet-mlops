"""Tests de validation des transactions."""

import pandas as pd
import pytest

from aml.data.validate import validate_transactions


def test_valid_transactions_pass(transactions: pd.DataFrame) -> None:
    report = validate_transactions(transactions)
    assert report["n_errors"] == 0
    assert report["n_rows"] == len(transactions)


def test_negative_amount_fails(transactions: pd.DataFrame) -> None:
    bad = transactions.copy()
    bad.loc[0, "amount_paid"] = -1
    with pytest.raises(RuntimeError):
        validate_transactions(bad)
