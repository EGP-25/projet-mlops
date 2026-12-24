# Cadrage

## Problème
Une cellule de conformité doit prioriser des virements à revoir. Le système note chaque **transaction**. L'évaluation porte aussi sur les circuits du fichier de motifs, sans utiliser ces circuits comme feature ni comme label d'entraînement.

## Métrique
Métrique principale de comparaison : `pr_auc`. Métrique opérationnelle : `recall_at_k`, toujours accompagnée de `max_recall_at_k` et `precision_at_k`.

## Choix de K
Les jours retenus ont au moins 322 positifs, et environ 452 positifs par jour en moyenne. Avec trois analystes, K = 300 laisse un rappel maximal d'environ 66 % (`3000 / 4522`). K = 100 aurait plafonné le rappel trop bas pour juger le modèle.

## Queue
L'audit confirme une queue atypique du 11 au 18 septembre 2022. `data.end_date = 2022-09-10`. Toutes les métriques portent sur la période retenue.

## Référence mesurée
`baseline_v0` a été entraînée sur la période retenue, K = 300.

| Jeu | recall_at_k | max_recall_at_k | precision_at_k | pr_auc |
|---|---|---|---|---|
| valid | 0,0056 | 0,5566 | 0,0100 | 0,0126 |
| test | 0,0136 | 0,6787 | 0,0200 | 0,0229 |

Découpage : train 3 248 921 lignes / 2 530 positifs ; valid 482 773 / 539 ; test 208 325 / 442.

## Candidat mesuré
LightGBM, K = 300, même découpage. Validation : `recall_at_k` = 0,1633, `pr_auc` = 0,1281. Test, lu une seule fois : `recall_at_k` = 0,1199, `precision_at_k` = 0,1767, `pr_auc` = 0,0809, `circuit_recall_at_k` = 0,2742. Le candidat dépasse la référence et reste sous le plafond de 67,9 %.

## Version 2
XGBoost remplace LightGBM depuis le 2026-12-24. Validation : `recall_at_k` = 0,3766, `pr_auc` = 0,4627. Test : `recall_at_k` = 0,4434, `precision_at_k` = 0,6533, `pr_auc` = 0,5064, `circuit_recall_at_k` = 0,7984. Détail : `docs/model_v2_xgboost.md`.

## Critère de succès
Un candidat est acceptable s'il atteint au moins la référence sur valid (`gate.min_recall_at_k_valid = 0,0056`) et s'il ne régresse pas sous la référence test (`gate.min_recall_at_k_test = 0,0136`). L'objectif du modèle principal est de dépasser cette référence. Le plafond test reste 67,9 % : K = 300 ne peut pas retrouver tous les positifs du jour de test.

## Données synthétiques
Les labels viennent du générateur IBM AML. Un bon score sur ce jeu ne prouve pas une performance réelle. Sur des données réelles, il resterait à valider les labels d'enquête, la qualité des virements, la tenue des agrégats et des circuits, le seuil et K, la dérive dans le temps, les écarts entre groupes, le travail réel des analystes, et le cadre légal. La liste complète est dans `MODEL_CARD.md`.
