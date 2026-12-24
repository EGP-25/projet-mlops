# Fiche modèle — AML Intelligence

Date : 2026-12-24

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
  "threshold": 0.06649813055992126,
  "pr_auc": 0.5064034075689128,
  "roc_auc": 0.983755100409661,
  "recall_at_k": 0.4434389140271493,
  "precision_at_k": 0.6533333333333333,
  "max_recall_at_k": 0.6787330316742082,
  "end_date": "2022-09-10",
  "n_test": 208325,
  "test_positives": 442,
  "circuit_recall_at_k": 0.7983870967741935,
  "baseline_v0_recall_at_k": 0.013574660633484163,
  "gain_vs_baseline_v0": 0.42986425339366513,
  "logreg_full_recall_at_k": 0.06561085972850679
}
```

## Explicabilité
Chaque alerte expose au plus trois motifs en français.
Le graphique global est `reports/shap_global.png` lorsqu'il a été généré.

## Écart entre groupes
```json
{
  "threshold": 0.06649813055992126,
  "groups": {
    "group_format": {
      "by_group": {
        "selection_rate": {
          "ACH": 0.01913781197592976,
          "Bitcoin": 0.00016310552927744252,
          "Cash": 0.0,
          "Cheque": 0.0,
          "Credit Card": 0.0,
          "Wire": 0.0
        },
        "recall": {
          "ACH": 0.5480769230769231,
          "Bitcoin": 0.0,
          "Cash": 0.0,
          "Cheque": 0.0,
          "Credit Card": 0.0,
          "Wire": 0.0
        }
      },
      "selection_rate_difference": 0.01913781197592976,
      "selection_rate_ratio": 0.0,
      "recall_difference": 0.5480769230769231,
      "recall_ratio": 0.0
    },
    "group_currency": {
      "by_group": {
        "selection_rate": {
          "Euro": 0.003193033381712627,
          "Shekel": 0.0027519329052548814,
          "Swiss Franc": 0.002174363222199213,
          "US Dollar": 0.002467158376067272,
          "Yuan": 0.0031492520526374985,
          "autres": 0.002973556586073843
        },
        "recall": {
          "Euro": 0.6339285714285714,
          "Shekel": 0.14285714285714285,
          "Swiss Franc": 0.35294117647058826,
          "US Dollar": 0.49162011173184356,
          "Yuan": 0.375,
          "autres": 0.4957983193277311
        }
      },
      "selection_rate_difference": 0.001018670159513414,
      "selection_rate_ratio": 0.6809710273160262,
      "recall_difference": 0.49107142857142855,
      "recall_ratio": 0.22535211267605634
    },
    "group_bank": {
      "by_group": {
        "selection_rate": {
          "autres": 0.0,
          "grande": 0.002798726891300904
        },
        "recall": {
          "autres": 0.0,
          "grande": 0.5158371040723982
        }
      },
      "selection_rate_difference": 0.002798726891300904,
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
Les alertes de la version 2 portent presque toutes sur les virements ACH : le rappel est nul sur les autres formats du jour de test. Les résultats varient aussi beaucoup d'un jour à l'autre (`docs/model_v2_xgboost.md`).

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
