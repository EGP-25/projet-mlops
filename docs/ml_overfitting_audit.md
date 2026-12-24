# Audit ML du champion AML

Date de l'audit : 2026-12-24. Lecture seule. Le champion, `reports/metrics.json`, les fichiers Parquet et le CSV source n'ont pas été modifiés.

Les métriques déjà publiées ont été relues dans `reports/metrics.json` et `models/candidate/valid_metrics.json`. Les métriques complémentaires ci-dessous ont été **recalculées** le 2026-12-24 en chargeant `artifacts/champion` et en scorant `train.parquet`, `valid.parquet` et `test.parquet`. Elles ne remplacent pas le rapport d'évaluation officiel. Sur le test, les scores du candidat et du champion exporté sont identiques : écart absolu maximal 0.

## 1. Résumé exécutif

Le champion LightGBM n'est pas invalidé par une fuite de label vérifiée. Le découpage est chronologique, avec un trou de 24 h. Les features d'historique n'utilisent que le passé. Le label et les circuits ne sont pas des variables d'entraînement.

Il existe un écart réel entre le train et la validation : ROC AUC 0,9589 contre 0,8787, et surtout `precision_at_k` 0,425 contre 0,293. Le test ne s'effondre pas : ROC AUC 0,9148. En revanche, les métriques opérationnelles du test sont plus faibles que celles de validation : `pr_auc` 0,0809, `recall_at_k` 0,1199, `precision_at_k` 0,1767.

Le score 1,0 n'est pas une probabilité calibrée. Sur le test, 269 scores valent exactement 1, dont 221 transactions négatives et 48 positives. Les 300 alertes stockées viennent de ce haut de classement : 269 y ont un score exactement égal à 1, et les 300 s'affichent `1.000` après arrondi à trois décimales.

**Verdict : B. Surapprentissage acceptable.** Conserver le champion. Documenter les limites. Ne pas le remplacer avant une expérience comparative qui batte la référence sans relire le test pour choisir le modèle.

## 2. Architecture du pipeline ML analysé

Chaîne vérifiée dans `dvc.yaml` et le code :

1. `src/aml/data/ingest.py` lit `data/raw/HI-Small_Trans.csv`, normalise les colonnes, coupe après `data.end_date = 2022-09-10`.
2. `src/aml/data/circuits.py` associe `HI-Small_Patterns.txt` aux transactions, pour l'évaluation seulement.
3. `src/aml/data/validate.py` contrôle le schéma Pandera.
4. `src/aml/features/builder.py` construit `data/processed/features.parquet` : 5 077 237 lignes, 56 colonnes.
5. `src/aml/data/split.py` écrit train, valid et test.
6. `src/aml/models/train.py` entraîne LightGBM sur le train, mesure la validation, calibre le seuil pour K = 300.
7. `src/aml/models/evaluate.py` lit le test une fois, score `models/candidate`, et écrit `reports/metrics.json`.
8. `scripts/export_champion.py` copie le candidat vers `artifacts/champion`.
9. `src/aml/flows/scoring.py` rescore le test jour par jour avec le champion et écrit les alertes dans SQLite. Le tableau de bord lit ces alertes, pas le CSV brut.

Le modèle servi est `lightgbm.sklearn.LGBMClassifier`, 400 arbres, `learning_rate` 0,05, `num_leaves` 63, `min_child_samples` 50, `subsample` 0,8, `colsample_bytree` 0,8, graine 42. `params.yaml` fixe `model.weighting: none`. Dans `get_params()` du champion : `scale_pos_weight = None`, `class_weight = None`, `is_unbalance = None`. Aucun suréchantillonnage n'apparaît dans `train.py`.

## 3. Audit Data Leakage

### 3.1 Variables d'entraînement

Fait observé : le modèle reçoit 50 features, listées par `all_feature_names()`. `label`, `tx_id`, `ts`, `src_account`, `dst_account` et `src_bank` sont dans le Parquet, mais pas dans la matrice d'entraînement. Le schéma du champion reprend exactement ces 50 noms.

Preuve : `src/aml/features/names.py`, `src/aml/models/train.py` (`features = all_feature_names()`), `artifacts/champion/feature_schema.json`, et le recalcul du 2026-12-24 (`label` absent des features, 50 colonnes).

Gravité : aucune sur ce point.

### 3.2 Lien direct avec le label

Fait observé : aucune feature n'est le label. Le test `test_label_permutation_does_not_change_features` vérifie qu'une permutation du label ne change pas les features.

Preuve : `tests/unit/test_features_causal.py`. `builder.py` conserve `label` seulement comme colonne de sortie. `windows.py` et `graph.py` ne lisent pas `label`.

Gravité : aucune fuite directe vérifiée.

Limite : le test de permutation porte sur un jeu unitaire, pas sur les 5 millions de lignes. Le code de construction, lui, ne calcule aucune feature à partir du label.

### 3.3 Transformations avant ou après le split

Fait observé : les features sont calculées sur toute la période retenue, **avant** le split. Le préprocesseur, lui, est ajusté sur le train seulement : encodage ordinal des catégorielles, imputation par la médiane, sans normalisation pour LightGBM.

Preuve : `dvc.yaml` enchaîne `features` puis `split`. `Preprocessor.fit` est appelé sur le train dans `train_lightgbm`. La docstring de `preprocess.py` indique l'ajustement sur le train uniquement.

Conséquence potentielle : calculer les features avant le split serait une fuite si une ligne voyait le futur. Ce n'est pas le cas si la causalité tient. Voir la section 4.

Gravité : faible, sous réserve de la causalité déjà testée.

### 3.4 Fuites entre Train, Validation et Test

Fait observé : le préprocesseur ne voit pas valid ni test. Le seuil est choisi sur valid, pas sur test. L'étape `train` de `dvc.yaml` ne lit que train et valid. `evaluate.py` est la seule étape d'évaluation qui lit `test.parquet`.

Les comptes se recouvrent largement :

- comptes train : 512 899 ; valid : 225 170 ; test : 148 023 ;
- train ∩ valid : 224 604 ;
- train ∩ test : 147 416, sur 148 023 comptes de test ;
- valid ∩ test : 137 094.

102 circuits traversent plusieurs splits scorés.

Preuve : recalcul du 2026-12-24 sur les Parquet et `circuits.parquet` ; `reports/split_summary.json` indique aussi `circuits_crossing_periods = 102`.

Ce recouvrement de comptes n'est pas classé comme fuite. En production AML, les mêmes comptes reviennent. Les features n'utilisent que l'historique antérieur à la transaction scorée. Le label d'une transaction de test n'entre pas dans les features d'une transaction de train. Le recouvrement des identifiants de compte n'est donc pas, à lui seul, une lecture du label de test.

Gravité : le recouvrement de comptes est attendu. Le passage de circuits d'une période à l'autre est un fait d'évaluation, traité en section 5.

### 3.5 Features temporelles et comportementales

Fait observé : les fenêtres 6 h, 24 h et 72 h comptent les événements dans `[t - fenêtre, t[`, donc strictement avant l'instant scoré. Les lignes de même horodatage ne se voient pas. Les features de graphe du jour D sont calculées sur `[D - 72 h, D[`, donc sans le jour courant. `pair_seen_before` ne regarde que les arêtes de cette fenêtre historique.

Preuve : `src/aml/features/windows.py` (`stats` s'arrête à `bisect_left` sur `ts`), `src/aml/features/graph.py` (`mask_hist = (ts >= start) & (ts < day)`), tests `test_causality_truncated_equals_full`, `test_future_amounts_do_not_change_past` et `test_same_timestamp_rows_do_not_see_each_other`.

Gravité : aucune fuite temporelle vérifiée dans ce code.

## 4. Audit du découpage temporel

Fait observé : le split suit le temps, avec un délai de label de 24 h.

- `tmin` 2022-09-01 00:00:00, `tmax` 2022-09-10 23:59:00.
- Coupures : `c1` 2022-09-06 23:59:24, `c2` 2022-09-08 23:59:12.
- Train : `ts < c1`, soit 2022-09-01 à 2022-09-06. 3 248 921 lignes, 2 530 positifs, taux 0,0779 %.
- Validation : `ts >= c1 + 24 h` et `ts < c2`, uniquement le 2022-09-08. 482 773 lignes, 539 positifs, taux 0,1116 %.
- Test : `ts >= c2 + 24 h`, uniquement le 2022-09-10. 208 325 lignes, 442 positifs, taux 0,2122 %.
- 1 137 218 lignes de `features.parquet` ne sont dans aucun des trois jeux. Elles tombent dans les trous de 24 h autour du 7 et du 9 septembre.

Preuve : `src/aml/data/split.py`, `reports/split_summary.json`, recalcul des min/max de `ts`.

Le futur n'entre pas dans le passé : train avant validation, validation avant test, avec un jour vide entre eux. Les fenêtres de features restent bornées par l'instant de prédiction, y compris pour une ligne de test dont l'historique peut inclure des jours de train ou de validation déjà écoulés. C'est de l'historique passé, pas une lecture du futur.

Limite de protocole, pas une fuite : validation et test ne contiennent chacun qu'un seul jour. La stabilité n'est donc pas mesurée sur plusieurs jours de validation ou de test. Les agrégations historiques d'une ligne de test peuvent utiliser des transactions de train ou de valid déjà passées. C'est le protocole temporel prévu, pas une fuite de futur.

Gravité : moyenne pour la généralisation, faible pour la causalité.

## 5. Audit des circuits AML

Construction : `parse_patterns` lit les blocs `BEGIN LAUNDERING ATTEMPT` de `HI-Small_Patterns.txt`. `link_circuits` apparie chaque ligne de motif à un `tx_id` par horodatage, comptes et montant payé. Résultat : 3 209 lignes, 370 circuits, 655 lignes non appariées. Ces 655 lignes sont hors période retenue, d'après `docs/DATA_CARD.md`.

Les circuits ne sont pas des features et ne servent pas de label d'entraînement. Le label d'entraînement reste `Is Laundering`.

Définition exacte, dans `circuit_recall_at_k` : parmi les circuits dont au moins une transaction appariée appartient au jeu scoré, part des circuits dont au moins une de ces transactions est dans le top K de son jour. Valeur recalculée sur le test : `0.27419354838709675`, identique à `reports/metrics.json`.

Fait observé : 124 circuits touchent le test. Parmi eux :

- 64 circuits n'ont de transactions appariées que dans le test ; `circuit_recall_at_k` = 0,203125 ;
- 60 circuits ont aussi des transactions dans train ou valid ; `circuit_recall_at_k` = 0,35.

102 circuits ont des transactions dans plus d'un split scoré, y compris hors test. Un circuit commencé pendant le train peut donc se terminer pendant le test.

Preuve : recalcul du 2026-12-24 sur `circuits.parquet` et les trois splits.

Ce chevauchement n'est pas une fuite de label : le modèle ne reçoit pas l'identifiant de circuit. En revanche, les premières transactions d'un circuit peuvent avoir été vues à l'entraînement, et les suivantes évaluées plus tard. C'est compatible avec un flux temporel. Le rappel est plus élevé sur les circuits déjà commencés que sur les circuits entièrement dans le test. L'audit n'a pas isolé la cause : taille, type de motif, ou historique déjà vu. La différence 0,35 contre 0,203 est un fait mesuré. L'attribuer uniquement à une fuite resterait une hypothèse.

Les relations entre comptes entrent dans les features de graphe, calculées seulement sur les 72 h précédant le jour scoré. Une arête future n'est pas utilisée. Le chevauchement des comptes entre splits n'est pas classé comme fuite, pour la raison donnée en section 3.4.

Gravité : faible pour la fuite, moyenne pour l'interprétation de `circuit_recall_at_k`.

## 6. Analyse du surapprentissage

Métriques recalculées avec le champion exporté, mêmes fichiers que l'entraînement et l'évaluation :

| Jeu | ROC AUC | PR-AUC | recall_at_k | precision_at_k |
|---|---|---|---|---|
| Train | 0,958896 | 0,294692 | 0,302372 | 0,425000 |
| Validation | 0,878704 | 0,128064 | 0,163265 | 0,293333 |
| Test | 0,914840 | 0,080946 | 0,119910 | 0,176667 |

Les valeurs de validation et de test déjà publiées sont retrouvées : `valid_roc_auc = 0.8787039357016057`, `valid_pr_auc = 0.12806385752123817`, test `roc_auc = 0.9148402970666824`, test `pr_auc = 0.08094627731212344`. Le ROC AUC d'entraînement n'est pas enregistré dans MLflow. Il a été recalculé ici, sans réentraîner.

Écarts de ROC AUC : train − validation = 0,0802 ; train − test = 0,0441. L'écart train / validation est réel. Le test n'est pas plus bas que la validation.

Pourquoi le ROC AUC de test dépasse celui de validation : ce ne sont pas les mêmes jours, ni les mêmes taux de positifs. Le test a 0,212 % de positifs, la validation 0,112 %. Le ROC AUC mesure le classement global des positifs contre les négatifs. Il peut monter alors que le haut du classement, celui qui produit les 300 alertes, se dégrade. C'est ce qui se produit : `recall_at_k` passe de 0,163 sur validation à 0,120 sur test, et `precision_at_k` de 0,293 à 0,177. Le PR-AUC baisse aussi, de 0,128 à 0,081. Le ROC AUC de test, plus élevé, ne signifie donc pas que le modèle opérationnel est meilleur sur le test. Les deux jeux n'ont chacun qu'un jour, donc l'écart peut aussi venir de la journée elle-même, pas seulement d'une meilleure généralisation.

Stabilité : un seul jour de validation et un seul jour de test. On ne peut pas conclure à une stabilité multi-jours. Sur le train, qui couvre six jours, `recall_at_k` et `precision_at_k` restent nettement au-dessus de valid et de test. C'est le signe le plus clair d'un ajustement trop fort au train.

Par classe, médiane du score :

| Jeu | Médiane label 0 | Médiane label 1 |
|---|---|---|
| Train | 5,63e-186 | 0,0884 |
| Validation | 4,58e-299 | 0,00359 |
| Test | 8,34e-168 | 0,00499 |

Les positifs sont mieux scorés que les négatifs, mais beaucoup de positifs restent sous 0,5. Sur le test, le rappel au seuil 0,5 n'est que 0,269.

Gravité : moyenne. Le surapprentissage existe, surtout visible sur les métriques de tête de liste. Il ne rend pas l'évaluation inutilisable.

## 7. Analyse des scores égaux à 1.0

Fait observé sur le test complet : 269 scores exactement égaux à 1, sur 208 325 lignes. Parmi eux, 48 sont positifs et 221 sont négatifs. La médiane de tous les scores de test est `7.78e-167`. Sur le train, 326 scores valent exactement 1, dont 219 positifs et 107 négatifs. Sur la validation, 239 scores valent exactement 1, dont 74 positifs et 165 négatifs.

Fait observé sur les alertes stockées : 300 alertes, toutes le 2022-09-10, dont 269 avec `risk_score = 1`. Le minimum stocké est `0.9999999999999971`. Ces 300 identifiants sont exactement ceux retenus par la règle quotidienne : seuil, puis plafond K = 300. Sur le test, 341 lignes dépassent le seuil ; 41 sont écartées par le plafond.

Fait observé à l'affichage : `formatScore` utilise `toFixed(3)`. Les 300 scores stockés sont tous `>= 0,9995`, donc les 300 alertes s'affichent `1.000`. Le graphique « Scores des alertes » charge les 24 premières alertes du dernier jour, triées par score décroissant.

Preuve : recalcul du champion sur `test.parquet` ; table `alerts` et `daily_runs` de `data/app/aml.db` ; `web/src/App.tsx` ; `src/aml/alerts/repository.py`.

Le tableau de bord montre le haut de file. Il ne montre pas la distribution complète. Un score affiché `1.000` peut être un arrondi, et même un score exactement égal à 1 n'est pas une preuve.

Calibration : le score n'est pas une probabilité fiable. Sur le test :

- tranche `>= 0,999` : 594 lignes, score moyen 0,99997, taux de positifs 0,162 ;
- tranche `[0,9 ; 0,999[` : 79 lignes, score moyen 0,966, taux de positifs 0,203 ;
- tranche `[0,5 ; 0,9[` : 88 lignes, taux de positifs 0,080.

Sur la validation, la tranche `[0,9 ; 0,999[` a un score moyen 0,979 et un taux de positifs 0,092. Le Brier score de test vaut 0,00447. Le score moyen de test vaut 0,00435, pour un taux de positifs 0,00212. Le Brier paraît bas parce que presque toutes les lignes sont négatives et scorées près de zéro. Il ne prouve pas que les scores hauts sont calibrés.

Cause vérifiée : LightGBM produit des probabilités très concentrées. Le seuil calibré sur la validation vaut `0.9999999999994671`. Aucune pondération de classe ni aucun suréchantillonnage n'a été utilisé. La saturation à 1 n'est donc pas expliquée par un rééquilibrage.

Gravité : moyenne pour l'interprétation métier, faible pour le classement. L'analyste ne doit pas lire `1.000` comme « 100 % de blanchiment ».

## 8. Évaluation complémentaire

Recalcul du 2026-12-24, champion exporté, jeux Parquet existants. Seuil = `0.9999999999994671`. Le seuil 0,5 est donné seulement comme lecture complémentaire. La règle quotidienne n'est pas identique au seuil seul : elle garde les scores `>= seuil`, puis plafonne à K = 300.

### Test, seuil 0,5

- Precision 0,1564
- Recall 0,2692
- F1 0,1978
- Matrice : TN 207241, FP 642, FN 323, TP 119

### Test, seuil seul, sans plafond K

- 341 lignes au-dessus du seuil
- Precision 0,1672
- Recall 0,1290
- F1 0,1456
- Matrice : TN 207599, FP 284, FN 385, TP 57

### Test, règle quotidienne seuil puis K = 300

- Precision 0,1767, égale à `precision_at_k`
- Recall 0,1199, égal à `recall_at_k`
- 53 positifs et 247 négatifs parmi les 300 alertes
- F1 de cette règle : 0,142857, calculé à partir de ces 53 vrais positifs

### Test, métriques de rang déjà définies par le projet

- PR-AUC 0,08094627731212344
- Precision@K 0,17666666666666667
- Recall@K 0,11990950226244344
- Recall par circuit 0,27419354838709675
- Recall par circuit, circuits entièrement dans le test : 0,203125 sur 64 circuits
- Recall par circuit, circuits déjà commencés avant le test : 0,35 sur 60 circuits

### Validation, seuil

Sur la validation, le seuil produit exactement 300 alertes. Les métriques au seuil coïncident donc avec `precision_at_k` et `recall_at_k`.

- Precision 0,2933
- Recall 0,1633
- F1 0,2098
- Matrice : TN 482022, FP 212, FN 451, TP 88

### Distribution des scores par classe, test

- Négatifs : 207 883 lignes, médiane `8.34e-168`, moyenne 0,00376, 221 scores exactement égaux à 1
- Positifs : 442 lignes, médiane 0,00499, moyenne 0,282, 48 scores exactement égaux à 1

L'accuracy dépasse 0,995 sur les trois jeux, aux deux seuils recalculés. Elle n'est pas informative : la classe négative dépasse 99,7 % des lignes.

## 9. Risques identifiés

1. **Surapprentissage léger.** Fait : ROC AUC train 0,959 contre validation 0,879 ; `precision_at_k` train 0,425 contre test 0,177. Preuve : recalcul du champion. Gravité : moyenne. Conséquence : le haut de liste se dégrade hors train. Correction : expériences de régularisation, sans remplacer le champion automatiquement.

2. **Scores non calibrés.** Fait : score 1,0 avec seulement 16 % de positifs dans la tranche test `>= 0,999` ; les 300 alertes s'affichent toutes `1.000`. Preuve : distribution recalculée et `formatScore`. Gravité : moyenne. Conséquence : un analyste peut surinterpréter `1.000`. Correction : afficher le score comme un rang, et documenter la calibration dans la fiche modèle.

3. **Validation et test sur un seul jour.** Fait : valid = 8 septembre, test = 10 septembre. Preuve : min/max de `ts`. Gravité : moyenne. Conséquence : la métrique peut dépendre du jour. Correction : le dire en soutenance ; ne pas présenter ces chiffres comme une stabilité longue.

4. **ROC AUC trompeur.** Fait : test ROC AUC 0,915 > validation 0,879, alors que `recall_at_k` et `pr_auc` baissent. Preuve : tableau de la section 6. Gravité : moyenne. Conséquence : une conclusion fondée seulement sur le ROC AUC serait fausse. Correction : juger le modèle sur `recall_at_k`, `precision_at_k` et `pr_auc`.

5. **Circuits à cheval sur plusieurs périodes.** Fait : 102 circuits traversent les splits scorés ; sur le test, le rappel par circuit vaut 0,35 pour 60 circuits déjà commencés et 0,203 pour 64 circuits entièrement dans le test. Preuve : recalcul et `split_summary.json`. Gravité : faible pour la fuite, car le circuit n'est pas une feature. Conséquence : le `circuit_recall_at_k` global mélange ces deux populations. Correction : publier les deux rappels à côté de la valeur globale. La cause de l'écart n'est pas isolée.

Aucun de ces points n'est une fuite de label vérifiée.

## 10. Recommandations

Conserver le champion 1 comme référence.

Ne pas relancer d'entraînement pour « faire monter » le ROC AUC. La métrique de décision du projet reste `recall_at_k`, avec K = 300.

Si une expérience est lancée plus tard, la faire sur train et validation seulement, puis comparer au champion sans promotion automatique :

- réduire `num_leaves` ou `n_estimators`, ou augmenter `min_child_samples` ;
- comparer la `precision_at_k` et la `recall_at_k` de validation, pas seulement le ROC AUC ;
- mesurer la calibration des scores hauts ;
- ne lire le test qu'après avoir figé le candidat.

Aucune de ces expériences n'a été lancée pendant cet audit. Le champion original reste la référence.

En soutenance, dire explicitement : score `1.000` ne veut pas dire certitude ; les données sont synthétiques ; il resterait à valider labels, seuil, K et dérive sur des données réelles.

## 11. Verdict final

**B. Surapprentissage acceptable : conserver le champion et documenter les limites.**

Justification :

- Pas de catégorie D : le label n'est pas une feature, le split est temporel, les fenêtres ne regardent pas le futur, le préprocesseur est ajusté sur le train, et le test n'a pas servi à entraîner ni à choisir le seuil. Le recouvrement des comptes a été examiné et n'est pas classé comme fuite.
- Pas de catégorie A : l'écart train / validation est réel, les scores hauts ne sont pas calibrés, et les métriques opérationnelles baissent du train vers le test.
- Pas de catégorie C pour l'instant : le test ROC AUC ne s'effondre pas, les métriques de test restent au-dessus de la référence `baseline_v0` (`recall_at_k` 0,0136), et aucune expérience nouvelle n'a encore montré qu'un modèle plus régularisé ferait mieux. Corriger sans cette preuve remplacerait le champion sans gain démontré.

Le champion peut être présenté, à condition de séparer trois faits : le classement global mesuré par le ROC AUC, la qualité des 300 alertes, et l'absence de calibration du score 1,0.
