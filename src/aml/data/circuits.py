"""Association des transactions aux circuits du fichier de motifs (évaluation seulement)."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from aml.config import load_params
from aml.logging_setup import setup_logging
from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def parse_patterns(path: Path) -> pd.DataFrame:
    """Lit HI-Small_Patterns.txt et renvoie une ligne par transaction de circuit."""
    rows: list[dict] = []
    circuit_id = -1
    pattern_type = ""
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("BEGIN LAUNDERING ATTEMPT"):
                circuit_id += 1
                pattern_type = line.split("-", 1)[1].split(":", 1)[0].strip()
                continue
            if line.startswith("END LAUNDERING ATTEMPT"):
                continue
            parts = line.split(",")
            if len(parts) < 11:
                continue
            rows.append(
                {
                    "circuit_id": circuit_id,
                    "pattern_type": pattern_type,
                    "ts": pd.to_datetime(parts[0], format="%Y/%m/%d %H:%M"),
                    "src_account": str(parts[2]),
                    "dst_account": str(parts[4]),
                    "amount_paid": float(parts[7]),
                    "label": int(parts[10]),
                }
            )
    return pd.DataFrame(rows)


def link_circuits(transactions: pd.DataFrame, patterns: pd.DataFrame) -> pd.DataFrame:
    """Associe chaque ligne de motif à un tx_id par clé métier."""
    left = patterns.copy()
    right = transactions[["tx_id", "ts", "src_account", "dst_account", "amount_paid"]].copy()
    right["src_account"] = right["src_account"].astype("string")
    right["dst_account"] = right["dst_account"].astype("string")
    left["src_account"] = left["src_account"].astype("string")
    left["dst_account"] = left["dst_account"].astype("string")
    merged = left.merge(right, on=["ts", "src_account", "dst_account", "amount_paid"], how="left")
    return merged


def build_circuits(
    transactions_path: Path | None = None,
    patterns_path: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Écrit circuits.parquet."""
    setup_logging()
    params = load_params()
    tx_path = transactions_path or (ROOT / "data" / "interim" / "transactions.parquet")
    pat_path = Path(patterns_path) if patterns_path else ROOT / params["data"]["patterns_path"]
    out = output_path or (ROOT / "data" / "interim" / "circuits.parquet")
    transactions = pd.read_parquet(tx_path)
    patterns = parse_patterns(pat_path)
    linked = link_circuits(transactions, patterns)
    out.parent.mkdir(parents=True, exist_ok=True)
    linked.to_parquet(out, index=False)
    missing = int(linked["tx_id"].isna().sum())
    LOGGER.info("Circuits : %s lignes, %s non appariées", len(linked), missing)
    return out


def main() -> None:
    build_circuits()


if __name__ == "__main__":
    main()
