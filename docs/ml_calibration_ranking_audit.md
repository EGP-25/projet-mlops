# Audit de calibration et de classement des alertes AML

Date : 2026-12-24. Le modèle champion, `reports/metrics.json`, les fichiers Parquet et le CSV source n'ont pas été modifiés. Aucune variante n'a été promue.

Les métriques de rang réutilisent les définitions de `src/aml/models/metrics.py` : tri par score décroissant, puis `tx_id` croissant, calcul par jour. K officiel = 300. Le champion est `artifacts/champion`. Les scores du candidat et du champion sont identiques sur le test.

Protocole temporel :

- le champion déjà entraîné sur le train reste le modèle de référence ;
- les calibrateurs sont ajustés sur la validation seulement ;
- le type de calibrateur est choisi sur la seconde moitié temporelle de la validation, après ajustement sur la première moitié ;
- le test sert uniquement à l'évaluation finale ;
- aucun label de test n'a servi à calibrer, à choisir un seuil, ni à choisir une méthode.

## 1. Pourquoi les scores sont extrêmes

Le service appelle `predict_proba` dans `src/aml/serving/model_store.py`. Ce score est la sigmoïde du score brut LightGBM.

Faits mesurés :

- Sur le test, le score brut va de -98 565,6 à 879,9. La médiane vaut -382,5.
- Dès que le score brut dépasse environ 36,9, la sigmoïde en `float64` vaut exactement 1,0. Sur le test, les 269 scores égaux à 1 ont un score brut entre 36,87 et 879,94.
- Parmi ces 269 scores saturés, 260 scores bruts restent distincts. La saturation détruit donc le classement à l'intérieur du groupe, sans détruire l'information du score brut.
- Le même phénomène existe sur la validation : 239 scores égaux à 1, et 239 scores bruts distincts.
- `params.yaml` fixe `model.weighting: none`. L'absence de pondération n'explique pas à elle seule la saturation : la cause vérifiée est la combinaison d'un score brut très étalé, d'une sigmoïde, et d'un arrondi `float64` à 1.

Conséquence pour le classement : `metrics.py` départage les égalités par `tx_id`. Sur la validation, les 24 premières alertes par probabilité sont toutes à 1,0 et sont donc ordonnées par `tx_id`. Elles contiennent 6 positifs. Sur le test, les 24 premières par probabilité contiennent 7 positifs.

## 2. Phase 1 — Calibration

### 2.1 Les scores du champion ne sont pas des probabilités

| Jeu | Brier | Log loss | ECE, 10 tranches égales | Score moyen | Taux de positifs |
|---|---|---|---|---|---|
| Train | 0,000739 | 0,006929 | 0,000489 | 0,000881 | 0,000779 |
| Validation | 0,002150 | 0,038348 | 0,002089 | 0,001953 | 0,001116 |
| Test | 0,004474 | 0,080379 | 0,004355 | 0,004347 | 0,002122 |

La log loss utilise un écrêtage à `1e-15` et `1 - 1e-15`, parce que des scores valent exactement 0 ou 1.

Le Brier et l'ECE globaux paraissent bas. Ils sont dominés par la classe négative : plus de 99 % des lignes ont un score inférieur à 0,1. Ils ne mesurent pas la qualité des scores d'alerte.

Diagramme de fiabilité du test, tranches de largeur 0,1 :

| Tranche | n | Score moyen | Taux réel de positifs |
|---|---|---|---|
| [0,0 ; 0,1[ | 207 117 | 0,000373 | 0,00144 |
| [0,1 ; 0,2[ | 250 | 0,152 | 0,044 |
| [0,2 ; 0,3[ | 129 | 0,240 | 0,047 |
| [0,3 ; 0,4[ | 36 | 0,348 | 0,111 |
| [0,4 ; 0,5[ | 32 | 0,446 | 0,094 |
| [0,5 ; 0,6[ | 24 | 0,544 | 0,042 |
| [0,6 ; 0,7[ | 19 | 0,648 | 0,105 |
| [0,7 ; 0,8[ | 14 | 0,746 | 0,000 |
| [0,8 ; 0,9[ | 31 | 0,858 | 0,129 |
| [0,9 ; 1,0] | 673 | 0,996 | 0,166 |

Haut de distribution du test :

| Tranche | n | Score moyen | Taux réel de positifs |
|---|---|---|---|
| [0,9 ; 0,99[ | 56 | 0,953 | 0,179 |
| [0,99 ; 0,999[ | 23 | 0,997 | 0,261 |
| [0,999 ; 0,999999[ | 125 | 0,99987 | 0,208 |
| [0,999999 ; 1,0[ | 200 | 0,99999998 | 0,149 |
| exactement 1,0 | 269 | 1,000 | 0,178 |

La tranche `>= 0,999` contient 594 lignes et 16,2 % de positifs, pour un score moyen d'environ 0,99997. Un score de 1,0 correspond à 17,8 % de positifs, pas à une certitude.

### 2.2 Calibration par classe

| Jeu | Classe | n | Score moyen | Médiane | Part `>= 0,999` | Part égale à 1 |
|---|---|---|---|---|---|---|
| Validation | 0 | 482 234 | 0,00158 | 4,58e-299 | 0,106 % | 0,034 % |
| Validation | 1 | 539 | 0,332 | 0,00359 | 27,5 % | 13,7 % |
| Test | 0 | 207 883 | 0,00376 | 8,34e-168 | 0,240 % | 0,106 % |
| Test | 1 | 442 | 0,282 | 0,00499 | 21,7 % | 10,9 % |

Les positifs reçoivent des scores plus élevés que les négatifs. La médiane des positifs reste pourtant très inférieure à 0,5. Le score sépare imparfaitement les classes et ne donne pas une probabilité lisible.

### 2.3 Distribution

Sur le test : 83 450 scores exactement égaux à 0, 269 exactement égaux à 1, médiane `7,78e-167`, 99e centile 0,018. La masse est collée à zéro, et la queue utile est collée à 1.

Conclusion de phase 1 : les scores du champion peuvent servir de scores de rang imparfaits. Ils ne peuvent pas être interprétés comme des probabilités.

## 3. Phase 2 — Classement

Définitions inchangées, mêmes fichiers, même K.

| Jeu | ROC AUC | PR-AUC | Precision@300 | Recall@300 | Recall circuit | Faux positifs dans les 300 |
|---|---|---|---|---|---|---|
| Train | 0,958896 | 0,294692 | 0,425000 | 0,302372 | 0,736364 | 1 035 sur 1 800 alertes, 6 jours |
| Validation | 0,878704 | 0,128064 | 0,293333 | 0,163265 | 0,387931 | 212 |
| Test | 0,914840 | 0,080946 | 0,176667 | 0,119910 | 0,274194 | 247 |

Sur le test, les 300 alertes contiennent 53 positifs et 247 faux positifs. Le plafond théorique `max_recall_at_k` vaut 0,6787 : K = 300 ne peut pas retrouver les 442 positifs.

### Sensibilité à K, champion, probabilités

| K | Validation Precision@K | Validation Recall@K | Validation FP | Test Precision@K | Test Recall@K | Test FP |
|---|---|---|---|---|---|---|
| 25 | 0,240 | 0,011 | 19 | 0,320 | 0,018 | 17 |
| 50 | 0,180 | 0,017 | 41 | 0,260 | 0,029 | 37 |
| 100 | 0,240 | 0,045 | 76 | 0,230 | 0,052 | 77 |
| 200 | 0,315 | 0,117 | 137 | 0,215 | 0,097 | 157 |
| 300 | 0,293 | 0,163 | 212 | 0,177 | 0,120 | 247 |
| 500 | 0,236 | 0,219 | 382 | 0,144 | 0,163 | 428 |
| 1 000 | 0,194 | 0,360 | 806 | 0,133 | 0,301 | 867 |

À K = 25, 50 et 100, le classement par probabilité est plus faible que le taux de positifs du groupe des scores égaux à 1. Sur la validation, ce groupe a 31,0 % de positifs, alors que Precision@50 par probabilité vaut 0,18. Le départage par `tx_id` place en tête des transactions qui ne sont pas les plus risquées parmi les ex aequo.

Le ROC AUC de test, 0,915, reste supérieur à celui de validation, 0,879. Le PR-AUC et Precision@300 baissent. Le ROC AUC ne doit pas servir seul à juger la qualité des alertes.

## 4. Phase 3 — Expériences contrôlées

Quatre variantes ont été scorées. Aucune ne réentraîne le champion.

1. Score brut LightGBM, utilisé seulement pour le rang.
2. Platt scaling : régression logistique sur le score brut, ajustée sur la validation. Un premier essai avec la pénalisation L2 par défaut, puis un essai sans pénalisation, donnent le même résultat utile : coefficient 0,000383, intercept -6,346.
3. Régression isotonique sur la probabilité du champion, ajustée sur la validation.
4. Régression isotonique sur le score brut, ajustée sur la validation. Cet essai a été ajouté après le constat de saturation, toujours sans label de test.

Choix du calibrateur sur la seconde moitié de validation, après ajustement sur la première moitié coupée à `2022-09-08 11:38:00` :

| Méthode | Brier | Log loss |
|---|---|---|
| Probabilité du champion | 0,002229 | 0,038262 |
| Platt | 0,001291 | 0,009679 |
| Isotonique sur probabilité | 0,001167 | 0,006062 |

L'isotonique gagne sur ce critère de calibration. Ce choix ne suffit pas à en faire une probabilité d'alerte : voir la phase 4.

Seuils recalculés sur la validation seulement, avec la règle de `choose_threshold_for_budget` :

| Variante | Seuil gelé sur validation | Alertes validation au-dessus du seuil | Lignes test au-dessus du seuil |
|---|---|---|---|
| Probabilité champion | 0,9999999999994671 | 300 | 341 |
| Score brut | 28,260561457304807 | 300 | 341 |
| Platt | 0,0017703154325072268 | 300 | 341 |
| Isotonique sur probabilité | 0,19837398373983742 | 276 | 304 |

Sur ces deux jours, le score de rang 300 du test vaut 0,9999999999999971, et celui de rang 301 vaut 0,9999999999999967. Tant que le seuil laisse au moins 300 lignes et reste inférieur ou égal au score de rang 300, le plafond K = 300 conserve les mêmes 300 transactions. Ajuster le seuil sans changer K ne change donc pas le lot officiel d'alertes sur ce test. Monter le seuil au-dessus du score de rang 300 réduirait le nombre d'alertes et le rappel.

## 5. Phase 4 — Comparaison

Les calibrateurs ci-dessous ont été réajustés sur toute la validation, puis évalués sur le test. Les métriques de validation de l'isotonique sont en partie en échantillon, puisque l'ajustement utilise les mêmes labels. Le test reste hors ajustement.

### 5.1 Validation, K = 300

| Variante | ROC AUC | PR-AUC | Brier | Precision@300 | Recall@300 | Recall circuit | FP / 300 |
|---|---|---|---|---|---|---|---|
| Champion, probabilité | 0,878704 | 0,128064 | 0,002150 | 0,293333 | 0,163265 | 0,387931 | 212 |
| Score brut | 0,871218 | 0,187165 | non applicable | 0,293333 | 0,163265 | 0,387931 | 212 |
| Platt | 0,871218 | 0,187165 | 0,001114 | 0,293333 | 0,163265 | 0,387931 | 212 |
| Isotonique, probabilité | 0,883372 | 0,124058 | 0,001015 | 0,300000 | 0,166976 | 0,405172 | 210 |
| Isotonique, score brut | 0,886618 | 0,179879 | 0,000973 | 0,303333 | 0,168831 | 0,405172 | 209 |

Le score brut n'est pas une probabilité : son Brier n'est pas calculé.

### 5.2 Test, évaluation finale, K = 300

| Variante | ROC AUC | PR-AUC | Brier | Precision@300 | Recall@300 | Recall circuit | FP / 300 |
|---|---|---|---|---|---|---|---|
| Champion, probabilité | 0,914840 | 0,080946 | 0,004474 | 0,176667 | 0,119910 | 0,274194 | 247 |
| Score brut | 0,915982 | 0,104080 | non applicable | 0,176667 | 0,119910 | 0,274194 | 247 |
| Platt | 0,915982 | 0,104080 | 0,002116 | 0,176667 | 0,119910 | 0,274194 | 247 |
| Isotonique, probabilité | 0,915314 | 0,073727 | 0,002050 | 0,176667 | 0,119910 | 0,274194 | 247 |
| Isotonique, score brut | 0,917002 | 0,094407 | 0,002002 | 0,180000 | 0,122172 | 0,290323 | 246 |

L'isotonique sur score brut retrouve 54 positifs au lieu de 53. Le gain de `recall_at_k` est 0,00226. Ce gain est réel sur ce jour de test, et trop petit pour justifier à lui seul un remplacement du champion.

### 5.3 Qualité de la tête de liste

La console affiche les premières alertes. Le graphique en charge 24.

| Variante | Validation Precision@24 | Test Precision@24 | Test Precision@25 | Test Precision@50 | Test Precision@100 |
|---|---|---|---|---|---|
| Champion, probabilité | 0,250 | 0,292 | 0,320 | 0,260 | 0,230 |
| Score brut | 0,917 | 0,625 | 0,600 | 0,300 | 0,190 |
| Isotonique, probabilité | 0,250 | 0,333 | 0,320 | 0,280 | 0,230 |
| Isotonique, score brut | non retenu comme critère principal | 0,625 | 0,600 | 0,340 | 0,270 |

Le score brut a été préféré sur la validation pour la tête de liste : Precision@24 passe de 0,250 à 0,917, Precision@25 de 0,240 à 0,920, Precision@50 de 0,180 à 0,840, Precision@100 de 0,240 à 0,520. Le test confirme le gain à 24, 25 et 50. Il ne le confirme pas à 100 ni à 200 : Precision@100 passe de 0,230 à 0,190, et Precision@200 de 0,215 à 0,145. À K = 300, le lot d'alertes est identique : 300 transactions en commun, même rappel, même précision. Seul l'ordre change.

### 5.4 Les scores calibrés restent-ils des probabilités ?

Platt, même sans pénalisation, écrase tous les scores. Sur le test, le score Platt maximal vaut 0,00245. Les 300 premières alertes ont un score Platt moyen de 0,00181, alors que 17,7 % d'entre elles sont positives. Le Brier global baisse parce que tous les scores se rapprochent du taux de base. La tête de liste n'est pas calibrée. Le Platt ainsi ajusté ne produit pas des probabilités utilisables.

Isotonique sur probabilité : le score maximal vaut 0,310. Sur le test, 291 lignes partagent ce plateau, avec 18,2 % de positifs. Les 300 premières ont un score moyen de 0,309 pour 17,7 % de positifs. C'est moins faux que 1,000, et encore trop haut. Le PR-AUC de test baisse de 0,0809 à 0,0737. Cette variante n'est pas retenue.

Isotonique sur score brut : sur le test, les 300 premières ont un score moyen de 0,196 pour 18,0 % de positifs. 8 lignes ont un score `>= 0,5`, dont 87,5 % de positifs. C'est la seule variante dont la tête de test se rapproche d'une fréquence observée. Elle ne suffit pas à déclarer une probabilité validée : un seul jour de test, 55 valeurs distinctes, et l'ajustement tient sur un seul jour de validation.

## 6. Recommandation

**Conserver le modèle champion. Adopter seulement une variante expérimentale d'ordonnancement : classer les alertes par le score brut LightGBM. Ne pas promouvoir cette variante automatiquement dans le service.**

Justification chiffrée :

- Le champion reste la référence de `recall_at_k` à K = 300 : validation 0,1633, test 0,1199.
- Le score brut conserve exactement les mêmes 300 alertes sur validation et sur test. Le rappel officiel ne change pas.
- Sur la validation, qui sert au choix, la tête de liste s'améliore fortement : 22 positifs dans les 24 premières alertes, contre 6 avec la probabilité saturée.
- Sur le test, lu seulement ensuite, les 24 premières alertes passent de 7 à 15 positifs. Precision@25 passe de 0,320 à 0,600.
- Ce gain n'est pas uniforme : sur le test, Precision@100 et Precision@200 baissent. La variante est donc limitée à l'ordre des alertes, pas présentée comme une hausse générale du rappel à tout K.
- Les probabilités actuelles ne doivent pas être affichées comme des probabilités. Les 300 alertes du tableau de bord s'affichent `1.000`, alors que 53 seulement sont positives.
- Platt est écarté : score maximal de test 0,00245 pour un taux de positifs de 17,7 % dans les 300 premières.
- L'isotonique sur probabilité est écartée pour le classement : PR-AUC de test 0,0737, inférieur au champion, et tête encore surévaluée.
- L'isotonique sur score brut reste une expérience documentée, pas une adoption. Elle améliore le test de 53 à 54 positifs dans les 300 alertes, et rapproche le score moyen de tête du taux observé. Un seul positif supplémentaire, sur un seul jour, ne justifie pas de remplacer le champion.

Le service continue donc d'utiliser le champion. Tant que l'ordonnancement par score brut n'est pas branché, les premières alertes affichées restent départagées par `tx_id` dès que plusieurs scores valent 1. Aucun score affiché ne doit être lu comme une probabilité de blanchiment.
