"""Validation stricte d'un vecteur de features à partir de feature_schema.json."""

from __future__ import annotations

import math
from typing import Any

NUMERIC_BOUNDS = {
    "hour": (0, 23),
    "dayofweek": (0, 6),
}


def validate_feature_payload(features: dict[str, Any], schema: dict) -> dict[str, Any]:
    """Vérifie présence, types et valeurs finies. Lève ValueError avec un message lisible."""
    expected = list(schema.get("features", []))
    categorical = set(schema.get("categorical", []))
    missing = [name for name in expected if name not in features]
    if missing:
        raise ValueError(f"Champs manquants : {', '.join(missing[:8])}")
    cleaned: dict[str, Any] = {}
    for name in expected:
        value = features[name]
        if name in categorical:
            if value is None or (isinstance(value, float) and math.isnan(value)):
                raise ValueError(f"Valeur invalide pour {name}.")
            if not isinstance(value, str):
                raise ValueError(f"Type invalide pour {name} : chaîne attendue.")
            cleaned[name] = value
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Type invalide pour {name} : nombre attendu.")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"Valeur non finie pour {name}.")
        if name in NUMERIC_BOUNDS:
            low, high = NUMERIC_BOUNDS[name]
            if number < low or number > high:
                raise ValueError(f"Valeur hors bornes pour {name}.")
        cleaned[name] = number
    return cleaned
