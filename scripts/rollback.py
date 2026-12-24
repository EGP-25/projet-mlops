"""Remet une version antérieure en service : alias MLflow et modèle exporté."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.models.registry import set_alias  # noqa: E402
from aml.models.versions import check_bundle, restore_version, version_dir  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage : python scripts/rollback.py <version>")
    version = sys.argv[1]
    try:
        check_bundle(version_dir(version))
    except (ValueError, FileNotFoundError) as exc:
        raise SystemExit(f"Retour arrière refusé, rien n'a changé : {exc}") from exc
    set_alias(version, "champion")
    restore_version(version)
    print(f"champion repositionné sur la version {version}. Redémarrer l'API pour la servir.")


if __name__ == "__main__":
    main()
