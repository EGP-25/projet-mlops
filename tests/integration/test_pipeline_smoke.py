"""Pipeline complet sur un petit jeu synthétique."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import make_transactions

from aml.data.split import temporal_split
from aml.data.validate import validate_transactions
from aml.features.builder import build_features
from aml.models.baseline import train_baseline_v0


def test_pipeline_smoke(tmp_path: Path, monkeypatch) -> None:
    transactions = make_transactions(n_days=12, per_day=40)
    # Assez de positifs pour le découpage de test, tout en restant un jeu minuscule.
    transactions.loc[transactions.index % 40 == 0, "label"] = 1
    validate_transactions(transactions)
    featured = build_features(transactions, include_history=True)
    train, valid, test, meta = temporal_split(featured, 0.6, 0.2, "24h")
    assert len(train) > 0 and len(valid) > 0 and len(test) > 0
    assert meta["valid_positives"] > 0
    metrics = train_baseline_v0(transactions)
    assert "test_recall_at_k" in metrics
    out = tmp_path / "features.parquet"
    featured.to_parquet(out, index=False)
    assert out.exists()
