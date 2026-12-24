"""Validation Pandera des transactions et des features."""

from __future__ import annotations

import json
import logging

import pandas as pd

from aml.data.schemas import features_schema, positive_rate_ok, timestamps_sorted, transactions_schema
from aml.logging_setup import setup_logging
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def _prepare_transactions(frame: pd.DataFrame) -> pd.DataFrame:
    prepared = frame.copy()
    for col in ("src_account", "dst_account", "src_bank", "dst_bank"):
        if col in prepared.columns:
            prepared[col] = prepared[col].astype("string").astype(str)
    prepared["ts"] = pd.to_datetime(prepared["ts"])
    return prepared


def validate_transactions(frame: pd.DataFrame) -> dict:
    """Valide le tableau et renvoie un rapport. Lève une erreur si une règle bloquante échoue."""
    prepared = _prepare_transactions(frame)
    schema = transactions_schema()
    errors: list[str] = []
    try:
        schema.validate(prepared, lazy=True)
    except Exception as exc:  # pandera.errors.SchemaErrors
        errors.append(str(exc))
    if prepared["ts"].isna().any():
        errors.append("ts contient des valeurs nulles.")
    if not timestamps_sorted(prepared):
        errors.append("ts n'est pas trié de façon croissante.")
    if prepared["tx_id"].duplicated().any():
        errors.append("tx_id n'est pas unique.")
    src_empty = (prepared["src_account"].astype(str).str.len() == 0).any()
    dst_empty = (prepared["dst_account"].astype(str).str.len() == 0).any()
    if src_empty or dst_empty:
        errors.append("Un identifiant de compte est vide.")
    rate = float(prepared["label"].mean()) if len(prepared) else 0.0
    if not positive_rate_ok(prepared):
        errors.append(f"Taux de positifs hors ]0, 5 %] : {rate:.4%}.")
    report = {
        "n_rows": int(len(prepared)),
        "positive_rate": rate,
        "n_errors": len(errors),
        "errors": errors,
    }
    if errors:
        raise RuntimeError("Validation bloquante : " + " | ".join(errors[:3]))
    return report


def validate_features(frame: pd.DataFrame) -> None:
    """Valide features.parquet."""
    features_schema().validate(frame, lazy=True)


def main() -> None:
    setup_logging()
    path = ROOT / "data" / "interim" / "transactions.parquet"
    frame = pd.read_parquet(path)
    report = validate_transactions(frame)
    out = ROOT / "reports" / "validation_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    LOGGER.info("Validation OK : %s lignes", report["n_rows"])


if __name__ == "__main__":
    main()
