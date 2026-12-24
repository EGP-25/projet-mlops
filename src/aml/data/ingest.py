"""Ingestion du CSV brut vers Parquet normalisé."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from aml.config import load_columns, load_params
from aml.logging_setup import setup_logging
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)

NORMALIZED_RAW = [
    "timestamp",
    "from_bank",
    "account_from",
    "to_bank",
    "account_to",
    "amount_received",
    "receiving_currency",
    "amount_paid",
    "payment_currency",
    "payment_format",
    "is_laundering",
]


def _normalize_header(header: list[str]) -> list[str]:
    """Normalise l'en-tête et distingue les deux colonnes Account."""
    low = [name.strip().lower().replace(" ", "_") for name in header]
    out: list[str] = []
    seen: dict[str, int] = {}
    for name in low:
        if low.count(name) > 1:
            index = seen.get(name, 0)
            seen[name] = index + 1
            if name == "account":
                name = "account_from" if index == 0 else "account_to"
            else:
                name = f"{name}_{index + 1}"
        out.append(name)
    return out


def _rename_map(columns_cfg: dict) -> dict[str, str]:
    return dict(columns_cfg["rename"])


def read_raw_csv(path: Path, columns_cfg: dict, chunksize: int = 500_000) -> pd.DataFrame:
    """Lit le CSV par morceaux et renvoie un tableau normalisé non trié."""
    with path.open(encoding="utf-8", newline="") as handle:
        header = handle.readline().strip().split(",")
    names = _normalize_header(header)
    frames: list[pd.DataFrame] = []
    reader = pd.read_csv(
        path,
        names=names,
        header=0,
        chunksize=chunksize,
        dtype={"account_from": "string", "account_to": "string", "from_bank": "string", "to_bank": "string"},
    )
    rename = _rename_map(columns_cfg)
    for chunk in reader:
        frames.append(chunk.rename(columns=rename))
    if not frames:
        raise ValueError(f"Fichier vide : {path}")
    frame = pd.concat(frames, ignore_index=True)
    frame["source_order"] = range(len(frame))
    return frame


def cast_transactions(frame: pd.DataFrame, columns_cfg: dict) -> pd.DataFrame:
    """Convertit les types et construit ts."""
    out = frame.copy()
    time_kind = columns_cfg.get("time_kind", "datetime")
    if time_kind == "step_hours":
        steps = pd.to_numeric(out["ts"], errors="coerce")
        out["ts"] = pd.Timestamp("2022-01-01") + pd.to_timedelta(steps, unit="h")
    else:
        fmt = columns_cfg.get("timestamp_format")
        out["ts"] = pd.to_datetime(out["ts"], format=fmt, errors="coerce")
    out["label"] = pd.to_numeric(out["label"], errors="coerce").astype("int8")
    for col in ("amount_received", "amount_paid"):
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
    text_cols = (
        "src_bank",
        "dst_bank",
        "src_account",
        "dst_account",
        "currency_received",
        "currency_paid",
        "payment_format",
    )
    for col in text_cols:
        out[col] = out[col].astype("string")
    return out


def assign_tx_id(frame: pd.DataFrame) -> pd.DataFrame:
    """Trie de façon stable par ts puis ordre d'origine, puis numérote tx_id."""
    ordered = frame.sort_values(["ts", "source_order"], kind="mergesort").reset_index(drop=True)
    ordered["tx_id"] = ordered.index.astype("int64")
    return ordered.drop(columns=["source_order"])


def apply_end_date(frame: pd.DataFrame, end_date: str | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Sépare la période retenue et la queue exclue (D1)."""
    if not end_date:
        empty = frame.iloc[0:0].copy()
        return frame, empty
    cutoff = pd.Timestamp(end_date) + pd.Timedelta(days=1)
    kept = frame.loc[frame["ts"] < cutoff].copy()
    tail = frame.loc[frame["ts"] >= cutoff].copy()
    return kept, tail


def ingest(
    raw_path: Path | None = None,
    interim_dir: Path | None = None,
    end_date: str | None = None,
    sample_rows: int | None = None,
) -> tuple[Path, Path]:
    """Exécute l'ingestion complète et écrit les deux Parquet."""
    setup_logging()
    params = load_params()
    columns_cfg = load_columns()
    raw = Path(raw_path) if raw_path else ROOT / params["data"]["raw_path"]
    out_dir = Path(interim_dir) if interim_dir else ROOT / "data" / "interim"
    out_dir.mkdir(parents=True, exist_ok=True)

    LOGGER.info("Lecture de %s", raw)
    frame = read_raw_csv(raw, columns_cfg)
    frame = cast_transactions(frame, columns_cfg)
    frame = assign_tx_id(frame)

    chosen_end = params["data"]["end_date"] if end_date is None else end_date
    kept, tail = apply_end_date(frame, chosen_end)

    chosen_sample = params["data"]["sample_rows"] if sample_rows is None else sample_rows
    if chosen_sample:
        kept = kept.iloc[: int(chosen_sample)].copy()

    tx_path = out_dir / "transactions.parquet"
    tail_path = out_dir / "excluded_tail.parquet"
    kept.to_parquet(tx_path, index=False)
    tail.to_parquet(tail_path, index=False)
    LOGGER.info("Transactions retenues : %s ; queue exclue : %s", len(kept), len(tail))
    return tx_path, tail_path


def main() -> None:
    ingest()


if __name__ == "__main__":
    main()
