"""Mesure le coût des fenêtres et des modes de graphe sur un extrait borné."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.config import load_params  # noqa: E402
from aml.features.graph import add_graph_features  # noqa: E402
from aml.features.windows import add_window_features, tx_level_features  # noqa: E402


def _read_prefix(path: Path, max_rows: int) -> pd.DataFrame:
    """Lit seulement le début du Parquet, déjà trié par temps."""
    parquet = pq.ParquetFile(path)
    batches = []
    seen = 0
    for batch in parquet.iter_batches(batch_size=min(max_rows, 50_000)):
        batches.append(batch.to_pandas())
        seen += len(batches[-1])
        if seen >= max_rows:
            break
    if not batches:
        raise SystemExit("transactions.parquet est vide.")
    frame = pd.concat(batches, ignore_index=True)
    return frame.iloc[:max_rows].copy()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-rows", type=int, default=20_000)
    args = parser.parse_args()
    path = ROOT / "data" / "interim" / "transactions.parquet"
    if not path.exists():
        raise SystemExit("transactions.parquet absent : lancer ingest avant le bench.")
    frame = _read_prefix(path, args.max_rows)
    featured = tx_level_features(frame)
    started = time.perf_counter()
    windowed = add_window_features(featured)
    window_s = time.perf_counter() - started

    results = {
        "rows": int(len(frame)),
        "window_seconds": window_s,
        "graph": {},
        "configured_graph_mode": load_params()["features"]["graph_mode"],
    }
    for mode in ("adjacency", "networkx"):
        started = time.perf_counter()
        add_graph_features(windowed.copy(), graph_mode=mode)
        results["graph"][mode] = time.perf_counter() - started
    out = ROOT / "reports" / "bench_features.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
