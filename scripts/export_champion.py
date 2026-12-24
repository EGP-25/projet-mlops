"""Exporte le champion MLflow vers artifacts/champion, sans dépendance runtime à MLflow."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.config import load_params  # noqa: E402
from aml.models.lineage import dvc_md5, git_commit  # noqa: E402
from aml.models.registry import champion_version  # noqa: E402
from aml.models.versions import archive_version  # noqa: E402


def _candidate_version(candidate: Path) -> str | None:
    path = candidate / "registry_version.txt"
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


def export_from_candidate(output_dir: Path | None = None) -> Path:
    """Exporte le candidat local. Utilisé si le registre n'est pas joignable."""
    target = output_dir or (ROOT / "artifacts" / "champion")
    candidate = ROOT / "models" / "candidate"
    version = None
    try:
        version = champion_version()
    except Exception:
        version = None
    candidate_version = _candidate_version(candidate)
    if version is not None and candidate_version is not None and version != candidate_version:
        raise SystemExit(
            f"Le candidat local est la version {candidate_version}, le champion est la version {version}. "
            "Utiliser scripts/rollback.py pour remettre une version archivée."
        )
    target.mkdir(parents=True, exist_ok=True)
    for name in ("model.joblib", "preprocessor.joblib", "feature_schema.json", "threshold.json"):
        shutil.copy2(candidate / name, target / name)
    shutil.copy2(ROOT / "config" / "reason_templates.yaml", target / "reason_templates.yaml")
    test_path = ROOT / "data" / "processed" / "test.parquet"
    if test_path.exists():
        test = pd.read_parquet(test_path)
        positives = test.loc[test["label"] == 1]
        negatives = test.loc[test["label"] == 0]
        keep_neg = max(0, 2000 - len(positives))
        demo = pd.concat([positives, negatives.head(keep_neg)], ignore_index=True)
        demo.to_parquet(target / "demo_features.parquet", index=False)
    metrics = {}
    metrics_path = ROOT / "reports" / "metrics.json"
    if metrics_path.exists():
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    info = {
        "model_version": version or "candidate",
        "model_type": json.loads((candidate / "feature_schema.json").read_text(encoding="utf-8")).get("model_type"),
        "git_commit": git_commit(),
        "data_hash": dvc_md5("data/interim/transactions.parquet"),
        "exported_at": datetime.now(UTC).isoformat(),
        "metrics": metrics,
        "registered_model": load_params()["mlflow"]["registered_model"],
    }
    (target / "model_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    if version is not None and output_dir is None:
        archive_version(target, version)
    print(f"Champion exporté vers {target}")
    return target


def main() -> None:
    candidate = ROOT / "models" / "candidate" / "model.joblib"
    if not candidate.exists():
        raise SystemExit("models/candidate absent : lancer l'entraînement avant l'export.")
    # L'artefact servi vient du dossier candidat déjà évalué, aligné sur l'alias champion après promotion.
    export_from_candidate()
    _ = joblib.load(ROOT / "artifacts" / "champion" / "model.joblib")


if __name__ == "__main__":
    main()
