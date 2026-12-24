"""Contrôle de métriques pour la CI (D10)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.models.gates import require_threshold  # noqa: E402


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    metrics_path = ROOT / "reports" / "metrics.json"
    if not metrics_path.exists():
        print("reports/metrics.json absent : contrôle ignoré avant le J1.")
        return
    params = yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))
    try:
        threshold = require_threshold(params["gate"]["min_recall_at_k_test"])
    except RuntimeError as exc:
        print(str(exc))
        raise SystemExit(1) from exc
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    value = float(metrics["recall_at_k"])
    if threshold is not None and value < float(threshold):
        print(f"régression : recall_at_k={value} < {threshold}")
        raise SystemExit(1)
    print(f"metrics gate OK : recall_at_k={value}")


if __name__ == "__main__":
    main()
