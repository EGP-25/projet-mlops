"""Tests de causalité des features."""

from __future__ import annotations

import pandas as pd

from aml.features.builder import build_features
from aml.features.names import all_feature_names


def _numeric_features(frame: pd.DataFrame) -> pd.DataFrame:
    skip = {"payment_format", "currency_paid"}
    cols = [name for name in all_feature_names() if name in frame.columns and name not in skip]
    return frame[["tx_id", *cols]].sort_values("tx_id").reset_index(drop=True)


def test_causality_truncated_equals_full(transactions: pd.DataFrame) -> None:
    full = build_features(transactions, include_history=True)
    cutoff = transactions["ts"].median()
    truncated_src = transactions.loc[transactions["ts"] <= cutoff].copy()
    truncated = build_features(truncated_src, include_history=True)
    left = _numeric_features(full.loc[full["ts"] <= cutoff])
    right = _numeric_features(truncated)
    pd.testing.assert_frame_equal(left, right, check_dtype=False, atol=1e-5)


def test_future_amounts_do_not_change_past(transactions: pd.DataFrame) -> None:
    cutoff = transactions["ts"].median()
    base = build_features(transactions, include_history=True)
    altered = transactions.copy()
    future = altered["ts"] > cutoff
    altered.loc[future, "amount_paid"] = altered.loc[future, "amount_paid"] * 9
    altered.loc[future, "amount_received"] = altered.loc[future, "amount_received"] * 9
    changed = build_features(altered, include_history=True)
    left = _numeric_features(base.loc[base["ts"] <= cutoff])
    right = _numeric_features(changed.loc[changed["ts"] <= cutoff])
    pd.testing.assert_frame_equal(left, right, check_dtype=False, atol=1e-5)


def test_label_permutation_does_not_change_features(transactions: pd.DataFrame) -> None:
    base = build_features(transactions, include_history=True)
    shuffled = transactions.copy()
    shuffled["label"] = shuffled["label"].sample(frac=1, random_state=0).to_numpy()
    other = build_features(shuffled, include_history=True)
    pd.testing.assert_frame_equal(_numeric_features(base), _numeric_features(other), check_dtype=False, atol=1e-5)


def test_same_timestamp_rows_do_not_see_each_other(transactions: pd.DataFrame) -> None:
    featured = build_features(transactions, include_history=True)
    tied = featured.loc[featured["ts"] == featured["ts"].max()]
    # Les lignes simultanées du même émetteur ne comptent pas la transaction jumelle.
    same_src = tied.loc[tied["src_account"] == "A0"]
    if len(same_src) >= 2:
        assert same_src["src_n_out_6h"].nunique() == 1


def test_edge_cases_zero_amount_and_no_history(transactions: pd.DataFrame) -> None:
    featured = build_features(transactions, include_history=True)
    first = featured.iloc[0]
    assert pd.isna(first["src_secs_since_last_in"]) or first["src_n_in_6h"] == 0
    zero = featured.loc[featured["tx_id"] == transactions.loc[transactions["amount_received"] == 0, "tx_id"].iloc[0]]
    assert float(zero["amount_ratio"].iloc[0]) == 1.0
    self_tx = transactions.copy()
    self_tx.loc[0, "dst_account"] = self_tx.loc[0, "src_account"]
    rebuilt = build_features(self_tx, include_history=True)
    assert int(rebuilt.loc[rebuilt["tx_id"] == 0, "is_self_transfer"].iloc[0]) == 1
