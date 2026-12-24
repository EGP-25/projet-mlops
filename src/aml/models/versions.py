"""Archives des versions exportées, pour un retour arrière réel du modèle servi."""

from __future__ import annotations

import shutil
from pathlib import Path

from aml.paths import ROOT

CHAMPION_DIR = ROOT / "artifacts" / "champion"
VERSIONS_DIR = ROOT / "artifacts" / "versions"
REQUIRED_FILES = (
    "model.joblib",
    "preprocessor.joblib",
    "feature_schema.json",
    "threshold.json",
    "model_info.json",
    "reason_templates.yaml",
)


def version_dir(version: str, root: Path | None = None) -> Path:
    """Dossier d'une version. Seul un numéro du registre est accepté."""
    if not str(version).isdigit():
        raise ValueError(f"Version invalide : {version}")
    return (root or VERSIONS_DIR) / str(version)


def archive_version(source: Path, version: str, root: Path | None = None) -> Path:
    """Copie un export complet dans l'archive de sa version."""
    target = version_dir(version, root)
    _copy_bundle(source, target)
    return target


def restore_version(version: str, champion: Path | None = None, root: Path | None = None) -> Path:
    """Remet une version archivée à la place du modèle servi."""
    target = champion or CHAMPION_DIR
    _copy_bundle(version_dir(version, root), target)
    return target


def check_bundle(source: Path) -> None:
    """Échoue si un fichier nécessaire au service manque."""
    missing = [name for name in REQUIRED_FILES if not (source / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Export incomplet dans {source} : {', '.join(missing)}")


def _copy_bundle(source: Path, target: Path) -> None:
    check_bundle(source)
    target.mkdir(parents=True, exist_ok=True)
    for item in sorted(source.iterdir()):
        if item.is_file():
            shutil.copy2(item, target / item.name)
