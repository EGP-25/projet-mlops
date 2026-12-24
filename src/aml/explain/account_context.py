"""Contexte historique d'un compte, borné strictement avant l'instant de l'alerte."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds

from aml.explain.neighborhood import transactions_path
from aml.paths import ROOT
from aml.privacy.masking import mask_account

ACCOUNT_COLUMNS = [
    "tx_id",
    "ts",
    "src_account",
    "dst_account",
    "amount_paid",
    "payment_format",
    "currency_paid",
]


def features_path() -> Path:
    """Jeu de features du test. L'environnement peut le remplacer pour les tests."""
    override = os.environ.get("AML_TEST_PATH", "").strip()
    if override:
        return Path(override)
    return ROOT / "data" / "processed" / "test.parquet"


def load_alert_transfer(path: Path, tx_id: int) -> dict | None:
    """Lit le virement de l'alerte, sans aucune ligne postérieure."""
    if not path.exists():
        return None
    dataset = ds.dataset(path, format="parquet")
    available = [name for name in ACCOUNT_COLUMNS if name in dataset.schema.names]
    if "tx_id" not in available:
        return None
    table = dataset.to_table(columns=available, filter=ds.field("tx_id") == int(tx_id))
    frame = table.to_pandas()
    if frame.empty:
        return None
    row = frame.iloc[0]
    return {
        "tx_id": int(row["tx_id"]),
        "ts": pd.Timestamp(row["ts"]),
        "src_account": str(row["src_account"]) if "src_account" in row else None,
        "dst_account": str(row["dst_account"]) if "dst_account" in row else None,
        "amount_paid": (
            float(row["amount_paid"]) if "amount_paid" in row and pd.notna(row["amount_paid"]) else None
        ),
        "payment_format": (
            None if "payment_format" not in row or pd.isna(row["payment_format"]) else str(row["payment_format"])
        ),
        "currency_paid": (
            None if "currency_paid" not in row or pd.isna(row["currency_paid"]) else str(row["currency_paid"])
        ),
    }


def load_feature_row(tx_id: int, path: Path | None = None) -> pd.Series | None:
    """Charge la ligne de features d'une transaction, ou None si elle est absente."""
    source = path or features_path()
    if not source.exists():
        return None
    dataset = ds.dataset(source, format="parquet")
    table = dataset.to_table(filter=ds.field("tx_id") == int(tx_id))
    frame = table.to_pandas()
    if frame.empty:
        return None
    return frame.iloc[0]


@lru_cache(maxsize=64)
def _prior_account_frame(path: str, account: str, cutoff_iso: str) -> pd.DataFrame:
    """Charge les virements du compte strictement antérieurs au cutoff."""
    dataset = ds.dataset(path, format="parquet")
    available = [name for name in ACCOUNT_COLUMNS if name in dataset.schema.names]
    cutoff = pd.Timestamp(cutoff_iso).to_pydatetime()
    account_filter = (ds.field("src_account") == account) | (ds.field("dst_account") == account)
    table = dataset.to_table(
        columns=available,
        filter=account_filter & (ds.field("ts") < cutoff),
    )
    frame = table.to_pandas()
    if frame.empty:
        return frame
    frame["ts"] = pd.to_datetime(frame["ts"])
    frame["src_account"] = frame["src_account"].astype("string")
    frame["dst_account"] = frame["dst_account"].astype("string")
    return frame.sort_values(["ts", "tx_id"], kind="mergesort")


def _side_stats(frame: pd.DataFrame, amount_col: str = "amount_paid") -> dict:
    if frame.empty:
        return {"n": 0, "total": 0.0, "mean": None, "last_amount": None, "last_ts": None}
    amounts = frame[amount_col].astype("float64")
    last = frame.iloc[-1]
    return {
        "n": int(len(frame)),
        "total": float(amounts.sum()),
        "mean": float(amounts.mean()),
        "last_amount": float(last[amount_col]),
        "last_ts": pd.Timestamp(last["ts"]).isoformat(),
    }


def clear_account_context_cache() -> None:
    """Vide le cache des virements antérieurs. Utile pour les tests."""
    _prior_account_frame.cache_clear()


def account_context_before(
    account: str,
    moment: pd.Timestamp,
    current_amount: float | None,
    path: Path | None = None,
) -> dict:
    """Statistiques du compte calculées uniquement sur les virements antérieurs."""
    source = path or transactions_path()
    cutoff = pd.Timestamp(moment)
    if not source.exists():
        return {
            "available": False,
            "reason": "Le jeu de virements n'est pas disponible pour reconstruire l'historique.",
            "cutoff": cutoff.isoformat(),
            "strictly_before": True,
            "account_id": account,
            "account_masked": mask_account(account),
        }
    prior = _prior_account_frame(str(source), str(account), cutoff.isoformat())
    if not prior.empty:
        future = prior.loc[prior["ts"] >= cutoff]
        if not future.empty:
            raise RuntimeError("L'historique contient une transaction non antérieure à l'alerte.")
    outgoing = prior.loc[prior["src_account"].astype(str) == str(account)] if not prior.empty else prior
    incoming = prior.loc[prior["dst_account"].astype(str) == str(account)] if not prior.empty else prior
    out_stats = _side_stats(outgoing)
    in_stats = _side_stats(incoming)
    n_prior = int(len(prior))
    first_ts = pd.Timestamp(prior["ts"].iloc[0]) if n_prior else None
    span_days = None
    frequency = None
    if first_ts is not None:
        span_days = max((cutoff - first_ts).total_seconds() / 86400.0, 1.0 / 24.0)
        frequency = n_prior / span_days
    evolution = None
    if len(outgoing) >= 4:
        midpoint = len(outgoing) // 2
        older = float(outgoing.iloc[:midpoint]["amount_paid"].mean())
        recent = float(outgoing.iloc[midpoint:]["amount_paid"].mean())
        evolution = {
            "older_mean": older,
            "recent_mean": recent,
            "delta": recent - older,
        }
    unusual = None
    if current_amount is not None and out_stats["mean"] not in (None, 0.0):
        unusual = {
            "current_amount": float(current_amount),
            "historical_mean_out": out_stats["mean"],
            "ratio_to_mean": float(current_amount) / float(out_stats["mean"]),
        }
    return {
        "available": True,
        "reason": None,
        "cutoff": cutoff.isoformat(),
        "strictly_before": True,
        "account_id": account,
        "account_masked": mask_account(account),
        "n_prior_transfers": n_prior,
        "outgoing": out_stats,
        "incoming": in_stats,
        "frequency_per_day": frequency,
        "span_days": span_days,
        "evolution": evolution,
        "unusual_vs_history": unusual,
    }
