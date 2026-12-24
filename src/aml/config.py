"""Chargement de params.yaml et des fichiers de configuration."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from aml.paths import PARAMS_PATH, ROOT


def load_yaml(path: Path) -> dict[str, Any]:
    """Lit un fichier YAML et renvoie un dictionnaire."""
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Le fichier {path} doit contenir un objet YAML.")
    return data


@lru_cache(maxsize=1)
def load_params() -> dict[str, Any]:
    """Charge params.yaml une seule fois."""
    return load_yaml(PARAMS_PATH)


def load_columns(path: str | Path | None = None) -> dict[str, Any]:
    """Charge le mapping de colonnes du jeu choisi."""
    params = load_params()
    columns_path = Path(path) if path else ROOT / params["data"]["columns_config"]
    if not columns_path.is_absolute():
        columns_path = ROOT / columns_path
    return load_yaml(columns_path)


def require_budget() -> int:
    """Renvoie K, ou échoue tant qu'il n'est pas fixé."""
    budget = load_params()["alerts"]["budget_per_day"]
    if budget is None:
        raise RuntimeError("alerts.budget_per_day est null : fixer K au jalon J1.")
    return int(budget)
