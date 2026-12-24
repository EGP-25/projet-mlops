"""Schémas Pandera des tables du pipeline."""

from __future__ import annotations

import numpy as np
import pandas as pd

from aml.features.names import all_feature_names, categorical_features

try:
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - dépend de la version installée
    import pandera as pa


def _finite_or_missing(series: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce")
    return numeric.isna() | np.isfinite(numeric)


def transactions_schema() -> pa.DataFrameSchema:
    """Schéma strict des transactions ingérées."""
    return pa.DataFrameSchema(
        {
            "tx_id": pa.Column(nullable=False, unique=True),
            "ts": pa.Column(nullable=False),
            "src_bank": pa.Column(nullable=False),
            "src_account": pa.Column(nullable=False, checks=pa.Check.str_length(min_value=1)),
            "dst_bank": pa.Column(nullable=False),
            "dst_account": pa.Column(nullable=False, checks=pa.Check.str_length(min_value=1)),
            "amount_received": pa.Column(float, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "amount_paid": pa.Column(float, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "currency_received": pa.Column(nullable=False),
            "currency_paid": pa.Column(nullable=False),
            "payment_format": pa.Column(nullable=False),
            "label": pa.Column(nullable=False, checks=pa.Check.isin([0, 1]), coerce=True),
        },
        coerce=False,
        strict=False,
    )


def features_schema() -> pa.DataFrameSchema:
    """Schéma de features.parquet : pas de valeur infinie, catégories en chaînes."""
    columns: dict[str, pa.Column] = {
        "tx_id": pa.Column(nullable=False, unique=True),
        "ts": pa.Column(nullable=False),
        "src_account": pa.Column(nullable=False),
        "dst_account": pa.Column(nullable=False),
        "label": pa.Column(nullable=False, checks=pa.Check.isin([0, 1])),
    }
    categorical = set(categorical_features())
    for name in all_feature_names():
        if name in categorical:
            columns[name] = pa.Column(nullable=False)
        else:
            columns[name] = pa.Column(nullable=True, checks=pa.Check(_finite_or_missing, element_wise=False))
    return pa.DataFrameSchema(columns, strict=False)


def positive_rate_ok(frame: pd.DataFrame, low: float = 0.0, high: float = 0.05) -> bool:
    """Vérifie que le taux de positifs reste dans la plage attendue."""
    if frame.empty:
        return False
    rate = float(frame["label"].mean())
    return low <= rate <= high and rate > 0.0


def timestamps_sorted(frame: pd.DataFrame) -> bool:
    """Vérifie l'ordre croissant de ts."""
    ts = pd.to_datetime(frame["ts"])
    return bool(ts.is_monotonic_increasing)
