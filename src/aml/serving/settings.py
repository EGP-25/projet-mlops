"""Paramètres du service, lus dans l'environnement."""

from __future__ import annotations

import os
from pathlib import Path

from aml.paths import ROOT

_ENV_LOADED = False


def load_local_env() -> None:
    """Charge `.env` sans écraser une variable déjà définie."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def api_keys() -> list[str]:
    load_local_env()
    raw = os.environ.get("AML_API_KEYS", "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def model_dir() -> Path:
    load_local_env()
    return Path(os.environ.get("AML_MODEL_DIR", str(ROOT / "artifacts" / "champion")))


def db_path() -> Path:
    load_local_env()
    return Path(os.environ.get("AML_DB_PATH", str(ROOT / "data" / "app" / "aml.db")))


def ranking_mode() -> str:
    """Mode de classement servi. Le défaut reste officiel, jamais expérimental."""
    from aml.alerts.ranking import OFFICIAL_RANKING, require_ranking_method
    from aml.config import load_params

    load_local_env()
    override = os.environ.get("AML_RANKING_MODE", "").strip()
    if override:
        return require_ranking_method(override)
    configured = load_params().get("alerts", {}).get("ranking_method", OFFICIAL_RANKING)
    return require_ranking_method(str(configured))
