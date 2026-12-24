"""Promotion d'un candidat vers l'alias champion."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.models.gates import candidate_accepted, require_threshold  # noqa: E402
from aml.models.registry import champion_valid_recall, champion_version, set_alias  # noqa: E402


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", action="store_true")
    parser.add_argument("--version")
    parser.add_argument("--recall", type=float)
    parser.add_argument("--champion-recall", type=float)
    args = parser.parse_args()
    params = yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))
    try:
        gate = require_threshold(params["gate"]["min_recall_at_k_valid"], bootstrap=args.bootstrap)
    except RuntimeError as exc:
        print(str(exc))
        raise SystemExit(1) from exc

    candidate_metrics = ROOT / "models" / "candidate" / "valid_metrics.json"
    recall = args.recall
    if recall is None and candidate_metrics.exists():
        recall = float(json.loads(candidate_metrics.read_text(encoding="utf-8"))["valid_recall_at_k"])
    if recall is None:
        print("recall du candidat introuvable")
        raise SystemExit(1)

    version = args.version
    version_file = ROOT / "models" / "candidate" / "registry_version.txt"
    if version is None and version_file.exists():
        version = version_file.read_text(encoding="utf-8").strip()
    if version is None:
        print("version du registre introuvable")
        raise SystemExit(1)

    champion_recall = args.champion_recall
    if champion_recall is None:
        champion_recall = champion_valid_recall()
    if gate is not None and not candidate_accepted(
        float(recall),
        float(gate),
        champion_recall,
        float(params["gate"]["min_gain_vs_champion"]),
    ):
        print("modèle refusé")
        raise SystemExit(1)

    current = None
    try:
        current = champion_version()
        set_alias(str(version), "champion")
    except Exception as exc:
        if args.bootstrap or args.version:
            print(f"alias non modifié dans MLflow : {exc}")
        else:
            raise
    print(json.dumps({"promoted": version, "previous": current, "bootstrap": args.bootstrap, "recall": recall}))


if __name__ == "__main__":
    main()
