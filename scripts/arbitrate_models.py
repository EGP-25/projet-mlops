"""Compare deux versions archivées sur un jour absent du train, de la validation et du test."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import joblib
import pandas as pd
import pyarrow.dataset as ds

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.config import require_budget  # noqa: E402
from aml.models.metrics import (  # noqa: E402
    max_recall_at_k,
    pr_auc,
    precision_at_k_per_day,
    recall_at_k_per_day,
    roc_auc,
)
from aml.models.versions import version_dir  # noqa: E402

SPLITS = ("train", "valid", "test")


def day_filter(day: date):
    start = datetime.combine(day, datetime.min.time())
    return (ds.field("ts") >= start) & (ds.field("ts") < start + timedelta(days=1))


def check_unused(day: date) -> None:
    """Refuse un jour déjà présent dans un des trois jeux."""
    for name in SPLITS:
        path = ROOT / "data" / "processed" / f"{name}.parquet"
        if ds.dataset(path).count_rows(filter=day_filter(day)):
            raise SystemExit(f"Comparaison refusée : le {day} appartient au jeu {name}.")


def score_day(day: date, versions: list[str]) -> pd.DataFrame:
    """Score le jour par lots, pour tenir dans la mémoire du poste."""
    bundles = {}
    for version in versions:
        folder = version_dir(version)
        bundles[version] = (joblib.load(folder / "model.joblib"), joblib.load(folder / "preprocessor.joblib"))
    features = bundles[versions[0]][1].feature_names
    source = ds.dataset(ROOT / "data" / "processed" / "features.parquet")
    parts = []
    for batch in source.to_batches(
        columns=["tx_id", "ts", "label", *features],
        filter=day_filter(day),
        batch_size=100_000,
        batch_readahead=1,
        fragment_readahead=1,
    ):
        frame = batch.to_pandas()
        if frame.empty:
            continue
        part = frame[["tx_id", "ts", "label"]].copy()
        for version, (model, preprocessor) in bundles.items():
            part[f"v{version}"] = model.predict_proba(preprocessor.transform(frame))[:, 1]
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--day", default="2022-09-09")
    parser.add_argument("--versions", nargs=2, default=["1", "2"])
    args = parser.parse_args()
    day = date.fromisoformat(args.day)
    check_unused(day)
    scored = score_day(day, args.versions)
    k = require_budget()
    labels = scored["label"].to_numpy()
    results = {
        version: {
            "recall_at_k": recall_at_k_per_day(scored, f"v{version}", k),
            "precision_at_k": precision_at_k_per_day(scored, f"v{version}", k),
            "pr_auc": pr_auc(labels, scored[f"v{version}"].to_numpy()),
            "roc_auc": roc_auc(labels, scored[f"v{version}"].to_numpy()),
        }
        for version in args.versions
    }
    current, challenger = (results[version] for version in args.versions)
    report = {
        "day": args.day,
        "k": k,
        "rows": int(len(scored)),
        "positives": int(labels.sum()),
        "max_recall_at_k": max_recall_at_k(scored, k),
        "rule": "Le challenger gagne si recall_at_k ET pr_auc sont strictement supérieurs.",
        "versions": results,
        "challenger_wins": all(challenger[name] > current[name] for name in ("recall_at_k", "pr_auc")),
    }
    out = ROOT / "reports" / f"arbitrage_{args.day}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
