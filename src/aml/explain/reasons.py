"""Conversion des features en phrases françaises neutres."""

from __future__ import annotations

from pathlib import Path

from aml.config import load_yaml
from aml.features.names import all_feature_names
from aml.paths import CONFIG_DIR


def load_templates(path: Path | None = None) -> dict[str, str]:
    target = path or (CONFIG_DIR / "reason_templates.yaml")
    data = load_yaml(target)
    return {str(k): str(v) for k, v in data.items()}


def render_reason(feature: str, value: float, templates: dict[str, str] | None = None) -> str:
    templates = templates or load_templates()
    template = templates.get(feature)
    if template is None:
        raise KeyError(f"Aucun modèle de phrase pour la feature {feature}.")
    if feature == "pair_seen_before":
        if float(value) >= 0.5:
            return "Ce couple émetteur-destinataire a déjà été observé récemment"
        return "Ce couple émetteur-destinataire n'a pas été observé récemment"
    try:
        return template.format(value=value)
    except (KeyError, ValueError):
        return template


def missing_templates(templates: dict[str, str] | None = None) -> list[str]:
    templates = templates or load_templates()
    return [name for name in all_feature_names() if name not in templates]
