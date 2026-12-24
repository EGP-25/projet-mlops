"""Le pipeline synthétique produit des métriques bornées."""

import sys
from pathlib import Path

from aml.data.split import temporal_split
from aml.features.builder import build_features

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from make_mini_champion import synthetic_transactions  # noqa: E402


def test_synthetic_features_and_split() -> None:
    transactions = synthetic_transactions(n_days=12, per_day=40, seed=42)
    features = build_features(transactions, include_history=True)
    train, valid, test, meta = temporal_split(features, 0.6, 0.2, "24h")
    assert len(train) > 0
    assert meta["train_rows"] == len(train)
    assert set(train["tx_id"]).isdisjoint(set(test["tx_id"]))
    assert "src_n_out_24h" in features.columns
