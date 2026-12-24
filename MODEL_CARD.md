# Fiche modèle — AML Intelligence

Date : 2026-12-22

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
{
  "k": 300,
  "threshold": 0.9999999999994671,
  "pr_auc": 0.08094627731212344,
  "roc_auc": 0.9148402970666824,
  "recall_at_k": 0.11990950226244344,
  "precision_at_k": 0.17666666666666667,
  "max_recall_at_k": 0.6787330316742082,
  "end_date": "2022-09-10",
  "n_test": 208325,
  "test_positives": 442,
  "circuit_recall_at_k": 0.27419354838709675,
  "baseline_v0_recall_at_k": 0.013574660633484163,
  "gain_vs_baseline_v0": 0.10633484162895929,
  "logreg_full_recall_at_k": 0.06561085972850679
}
```

## Explicabilité
Chaque alerte expose au plus trois motifs en français.
Le graphique global est `reports/shap_global.png` lorsqu'il a été généré.

## Écart entre groupes
```json
{
  "threshold": 0.9999999999994671,
  "groups": {
    "group_format": {
      "by_group": {
        "selection_rate": {
          "ACH": 0.0032554010062148565,
          "Bitcoin": 0.0013048442342195401,
          "Cash": 0.00014803118523635647,
          "Cheque": 0.002140141501120427,
          "Credit Card": 0.0008945647479795176,
          "Wire": 0.0004139643990616807
        },
        "recall": {
          "ACH": 0.13701923076923078,
          "Bitcoin": 0.0,
          "Cash": 0.0,
          "Cheque": 0.0,
          "Credit Card": 0.0,
          "Wire": 0.0
        }
      },
      "selection_rate_difference": 0.0031073698209785,
      "selection_rate_ratio": 0.0454724886285135,
      "recall_difference": 0.13701923076923078,
      "recall_ratio": 0.0
    },
    "group_currency": {
      "by_group": {
        "selection_rate": {
          "Euro": 0.0018867924528301887,
          "Shekel": 0.001572533088717075,
          "Swiss Franc": 0.002277904328018223,
          "US Dollar": 0.0019246418745236834,
          "Yuan": 0.0003374198627825891,
          "autres": 0.001132783461361464
        },
        "recall": {
          "Euro": 0.16071428571428573,
          "Shekel": 0.0,
          "Swiss Franc": 0.11764705882352941,
          "US Dollar": 0.09497206703910614,
          "Yuan": 0.0,
          "autres": 0.16806722689075632
        }
      },
      "selection_rate_difference": 0.001940484465235634,
      "selection_rate_ratio": 0.14812731976155663,
      "recall_difference": 0.16806722689075632,
      "recall_ratio": 0.0
    },
    "group_bank": {
      "by_group": {
        "selection_rate": {
          "autres": 0.0,
          "grande": 0.0016369912005722268
        },
        "recall": {
          "autres": 0.0,
          "grande": 0.12895927601809956
        }
      },
      "selection_rate_difference": 0.0016369912005722268,
      "selection_rate_ratio": 0.0,
      "recall_difference": 0.0,
      "recall_ratio": 1.0
    }
  },
  "limit": "Donn\u00e9es synth\u00e9tiques sans attribut sensible r\u00e9el : l'\u00e9cart mesur\u00e9 est op\u00e9rationnel."
}
```

## Limites
Labels issus d'un générateur synthétique. Une alerte est un signal à vérifier, pas une preuve d'irrégularité. Un score mesuré sur HI-Small ne prouve pas une performance en banque réelle.

## Ce qui resterait à valider sur des données réelles
- Les labels : ici ils viennent du générateur. En réel, il faudrait des dossiers déjà revus par une cellule de conformité, avec le délai réel avant confirmation.
- La qualité des virements : valeurs manquantes, corrections, doublons, retards d'horodatage, et comptes qui changent d'identifiant.
- Les variables : vérifier que les agrégats par compte et par fenêtre, ainsi que les motifs de circuits, séparent encore le risque hors du générateur.
- Le seuil et K = 300 : les recalibrer sur le volume réel et sur la capacité réelle des analystes.
- La stabilité : mesurer la dérive sur plusieurs mois, pas seulement sur la période courte de HI-Small.
- Les écarts entre groupes : les reprendre sur des groupes opérationnels réels, avec un effectif suffisant.
- L'usage : mesurer le taux de faux positifs, l'accord entre analystes, et le fait qu'aucune décision automatique n'est prise.
- Le cadre : base légale, durée de conservation, droits d'accès, et scoring d'un virement brut via un historique de compte réel.

## Revue humaine
Obligatoire. Toute décision est enregistrée dans le journal `decisions`.
