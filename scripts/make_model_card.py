"""Génère une fiche modèle à partir des métriques disponibles."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    metrics = {}
    metrics_path = ROOT / "reports" / "metrics.json"
    if metrics_path.exists():
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    fairness = {}
    fairness_path = ROOT / "reports" / "fairness.json"
    if fairness_path.exists():
        fairness = json.loads(fairness_path.read_text(encoding="utf-8"))
    limits = (ROOT / "docs" / "model_card_limits.md").read_text(encoding="utf-8").rstrip()
    text = f"""# Fiche modèle — AML Intelligence

Date : {date.today().isoformat()}

## Usage prévu
Classer des transactions selon un risque de blanchiment et proposer des alertes à un analyste.

## Usages interdits
- Décision automatique sur un compte ou une personne
- Accusation d'une personne
- Usage hors du jeu synthétique sans nouvelle validation

## Données
Jeu synthétique IBM AML HI-Small. Voir `docs/DATA_CARD.md`.

## Métriques
```json
{json.dumps(metrics, indent=2)}
```

## Explicabilité
Chaque alerte expose au plus trois motifs en français.
Le graphique global est `reports/shap_global.png` lorsqu'il a été généré.

## Écart entre groupes
```json
{json.dumps(fairness, indent=2)}
```

{limits}
"""
    (ROOT / "MODEL_CARD.md").write_text(text, encoding="utf-8")
    print("MODEL_CARD.md écrit.")


if __name__ == "__main__":
    main()
