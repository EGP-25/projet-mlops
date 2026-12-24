"""Entraîne un mini-modèle synthétique et écrit artifacts/champion (D7)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.explain.reasons import load_templates  # noqa: E402
from aml.features.builder import build_features  # noqa: E402
from aml.features.names import all_feature_names, categorical_features  # noqa: E402
from aml.models.metrics import choose_threshold_for_budget  # noqa: E402
from aml.models.preprocess import Preprocessor  # noqa: E402


def synthetic_transactions(n_days: int = 8, per_day: int = 40, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    accounts = [f"A{i}" for i in range(12)]
    start = pd.Timestamp("2022-09-01 08:00")
    tx_id = 0
    for day in range(n_days):
        for step in range(per_day):
            src = accounts[int(rng.integers(0, len(accounts)))]
            dst = accounts[int(rng.integers(0, len(accounts)))]
            # Quelques boucles pour que le modèle ait un signal.
            label = 1 if step % 11 == 0 else 0
            if label:
                src, dst = "A0", "A1"
            amount = float(rng.uniform(10, 5000) * (3 if label else 1))
            rows.append(
                {
                    "tx_id": tx_id,
                    "ts": start + pd.Timedelta(days=day, minutes=step * 7),
                    "src_bank": "B1" if src < "A6" else "B2",
                    "src_account": src,
                    "dst_bank": "B1" if dst < "A6" else "B2",
                    "dst_account": dst,
                    "amount_received": amount,
                    "amount_paid": amount,
                    "currency_received": "US Dollar",
                    "currency_paid": "US Dollar" if step % 5 else "Euro",
                    "payment_format": "ACH" if step % 2 == 0 else "Wire",
                    "label": label,
                }
            )
            tx_id += 1
    # Boucle explicite A0 -> A1 -> A2 -> A0
    base = start + pd.Timedelta(days=n_days - 1, hours=10)
    for offset, (src, dst) in enumerate((("A0", "A1"), ("A1", "A2"), ("A2", "A0"))):
        rows.append(
            {
                "tx_id": tx_id,
                "ts": base + pd.Timedelta(minutes=offset),
                "src_bank": "B1",
                "src_account": src,
                "dst_bank": "B1",
                "dst_account": dst,
                "amount_received": 9000.0,
                "amount_paid": 9000.0,
                "currency_received": "US Dollar",
                "currency_paid": "US Dollar",
                "payment_format": "Wire",
                "label": 1,
            }
        )
        tx_id += 1
    return pd.DataFrame(rows)


def write_champion(output_dir: Path | None = None) -> Path:
    target = output_dir or (ROOT / "artifacts" / "champion")
    target.mkdir(parents=True, exist_ok=True)
    transactions = synthetic_transactions()
    features = build_features(transactions, include_history=True)
    split_at = features["ts"].quantile(0.7)
    train = features.loc[features["ts"] < split_at]
    valid = features.loc[features["ts"] >= split_at]
    names = all_feature_names()
    preprocessor = Preprocessor(names, scale=False).fit(train)
    model = XGBClassifier(n_estimators=30, learning_rate=0.1, max_depth=4, random_state=42)
    model.fit(preprocessor.transform(train), train["label"].to_numpy())
    scores = model.predict_proba(preprocessor.transform(valid))[:, 1]
    threshold, mean_alerts = choose_threshold_for_budget(scores, valid["ts"], k=5)
    joblib.dump(model, target / "model.joblib")
    joblib.dump(preprocessor, target / "preprocessor.joblib")
    (target / "feature_schema.json").write_text(
        json.dumps({"features": names, "categorical": categorical_features()}, indent=2),
        encoding="utf-8",
    )
    (target / "threshold.json").write_text(
        json.dumps({"threshold": threshold, "valid_mean_alerts": mean_alerts}, indent=2),
        encoding="utf-8",
    )
    (target / "model_info.json").write_text(
        json.dumps(
            {
                "model_version": "mini-0",
                "model_type": "xgboost",
                "git_commit": "synthetic",
                "data_hash": "synthetic",
                "metrics": {"valid_rows": int(len(valid))},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    templates = load_templates()
    (target / "reason_templates.yaml").write_text(
        "\n".join(f"{key}: \"{value}\"" for key, value in templates.items()),
        encoding="utf-8",
    )
    demo = features.tail(min(200, len(features))).copy()
    demo.to_parquet(target / "demo_features.parquet", index=False)
    print(f"Mini champion écrit dans {target}")
    return target


def main() -> None:
    write_champion()


if __name__ == "__main__":
    main()
