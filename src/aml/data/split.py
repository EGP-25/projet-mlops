"""Découpage temporel avec délai de labels."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from aml.config import load_params
from aml.logging_setup import setup_logging
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def temporal_split(
    frame: pd.DataFrame,
    train_frac: float,
    valid_frac: float,
    label_delay: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Découpe selon la durée totale, avec un trou égal à label_delay."""
    if frame.empty:
        raise ValueError("Impossible de découper un tableau vide.")
    ts = pd.to_datetime(frame["ts"])
    tmin = ts.min()
    tmax = ts.max()
    span = tmax - tmin
    delay = pd.Timedelta(label_delay)
    c1 = tmin + span * float(train_frac)
    c2 = tmin + span * (float(train_frac) + float(valid_frac))
    train = frame.loc[ts < c1].copy()
    valid = frame.loc[(ts >= c1 + delay) & (ts < c2)].copy()
    test = frame.loc[ts >= c2 + delay].copy()
    meta = {
        "tmin": str(tmin),
        "tmax": str(tmax),
        "c1": str(c1),
        "c2": str(c2),
        "label_delay": str(label_delay),
        "train_rows": int(len(train)),
        "valid_rows": int(len(valid)),
        "test_rows": int(len(test)),
        "train_positives": int(train["label"].sum()) if "label" in train else 0,
        "valid_positives": int(valid["label"].sum()) if "label" in valid else 0,
        "test_positives": int(test["label"].sum()) if "label" in test else 0,
    }
    return train, valid, test, meta


def count_split_circuits(circuits: pd.DataFrame, train: pd.DataFrame, valid: pd.DataFrame, test: pd.DataFrame) -> int:
    """Compte les circuits dont les transactions tombent dans plusieurs périodes."""
    if circuits.empty or "tx_id" not in circuits:
        return 0
    period = {}
    for name, part in (("train", train), ("valid", valid), ("test", test)):
        for tx_id in part["tx_id"].tolist():
            period[int(tx_id)] = name
    split_count = 0
    matched = circuits.dropna(subset=["tx_id"])
    for _, group in matched.groupby("circuit_id"):
        periods = {period.get(int(tx_id)) for tx_id in group["tx_id"] if int(tx_id) in period}
        periods.discard(None)
        if len(periods) > 1:
            split_count += 1
    return split_count


def run_split(
    features_path: Path | None = None,
    circuits_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict:
    """Découpe features.parquet et écrit le résumé."""
    setup_logging()
    params = load_params()
    split_cfg = params["split"]
    src = features_path or (ROOT / "data" / "processed" / "features.parquet")
    out_dir = output_dir or (ROOT / "data" / "processed")
    frame = pd.read_parquet(src)
    train, valid, test, meta = temporal_split(
        frame,
        train_frac=split_cfg["train_frac"],
        valid_frac=split_cfg["valid_frac"],
        label_delay=split_cfg["label_delay"],
    )
    minimum = int(split_cfg["min_positives_per_split"])
    if meta["valid_positives"] < minimum or meta["test_positives"] < minimum:
        raise RuntimeError(
            f"Découpage refusé : valid={meta['valid_positives']} test={meta['test_positives']} "
            f"(minimum {minimum} positifs)."
        )
    circuits_file = circuits_path or (ROOT / "data" / "interim" / "circuits.parquet")
    split_circuits = 0
    if circuits_file.exists():
        split_circuits = count_split_circuits(pd.read_parquet(circuits_file), train, valid, test)
    meta["circuits_crossing_periods"] = split_circuits
    out_dir.mkdir(parents=True, exist_ok=True)
    train.to_parquet(out_dir / "train.parquet", index=False)
    valid.to_parquet(out_dir / "valid.parquet", index=False)
    test.to_parquet(out_dir / "test.parquet", index=False)
    report = ROOT / "reports" / "split_summary.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    LOGGER.info("Split écrit : train=%s valid=%s test=%s", len(train), len(valid), len(test))
    return meta


def main() -> None:
    run_split()


if __name__ == "__main__":
    main()
