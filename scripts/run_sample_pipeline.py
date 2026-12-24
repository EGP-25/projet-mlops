"""Pipeline court sur données synthétiques, utilisable quand le disque est saturé."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from aml.config import require_budget  # noqa: E402
from aml.data.split import temporal_split  # noqa: E402
from aml.features.builder import build_features  # noqa: E402
from aml.models.metrics import max_recall_at_k, pr_auc, recall_at_k_per_day  # noqa: E402
from aml.models.train import train_main_model  # noqa: E402
from make_mini_champion import synthetic_transactions, write_champion  # noqa: E402


def main() -> None:
    transactions = synthetic_transactions(n_days=12, per_day=50, seed=42)
    features = build_features(transactions, include_history=True)
    train, valid, test, meta = temporal_split(features, 0.6, 0.2, "24h")
    if valid.empty or test.empty or int(valid["label"].sum()) == 0 or int(test["label"].sum()) == 0:
        raise SystemExit("Échantillon synthétique insuffisant pour le découpage.")
    bundle = train_main_model(train, valid)
    matrix = bundle["preprocessor"].transform(test)
    scores = bundle["model"].predict_proba(matrix)[:, 1]
    scored = test[["tx_id", "ts", "label"]].copy()
    scored["risk_score"] = scores
    k = min(require_budget(), 5)
    metrics = {
        "sample": "synthetic",
        "k": k,
        "split": meta,
        "recall_at_k": recall_at_k_per_day(scored, "risk_score", k),
        "max_recall_at_k": max_recall_at_k(scored, k),
        "pr_auc": pr_auc(test["label"].to_numpy(), scores),
        "valid_recall_at_k": bundle["metrics"]["valid_recall_at_k"],
    }
    out = ROOT / "reports" / "sample_metrics.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(metrics, indent=2, default=str), encoding="utf-8")
    write_champion(ROOT / "artifacts" / "champion")
    print(json.dumps(metrics, indent=2, default=str))


if __name__ == "__main__":
    main()
