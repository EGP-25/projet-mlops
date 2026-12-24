# Version 2 : passage de LightGBM à XGBoost

Date : 2026-12-24. La version 1 (LightGBM) reste archivée et peut être remise en service.

## Pourquoi changer

La grille `run_experiments.py` plaçait déjà XGBoost (`xgb-6-0.05`) devant LightGBM en validation. Il n'avait pas été promu, car le test avait déjà été lu pour LightGBM. Il fallait donc un jour neuf pour trancher.

Le 2022-09-09 tombe dans le trou de 24 h (`label_delay`) entre la validation et le test. Il n'appartient ni au train, ni à la validation, ni au test, et n'a servi à aucun réglage.

## Règle fixée avant le calcul

XGBoost gagne seulement si `recall_at_k` **et** `pr_auc` sont supérieurs à ceux de LightGBM. Une seule évaluation, mêmes variables, même population, K = 300.

## Résultats

Arbitrage du 2022-09-09, 654 467 transactions dont 514 positives (`reports/arbitrage_2022-09-09.json`) :

| Modèle | recall_at_k | precision_at_k | pr_auc | roc_auc |
|---|---|---|---|---|
| v1 LightGBM | 0,0525 | 0,0900 | 0,0199 | 0,8884 |
| v2 XGBoost | 0,2043 | 0,3500 | 0,1971 | 0,9709 |

Intervalle à 95 % du gain, par rééchantillonnage des lignes (300 tirages) : +0,12 à +0,19 pour `recall_at_k`, +0,14 à +0,21 pour `pr_auc`.

Test officiel du 2022-09-10, lu une fois pour XGBoost, **après** le choix (`reports/metrics.json`) :

| Modèle | recall_at_k | precision_at_k | pr_auc | roc_auc |
|---|---|---|---|---|
| v1 LightGBM | 0,1199 | 0,1767 | 0,0809 | 0,9148 |
| v2 XGBoost | 0,4434 | 0,6533 | 0,5064 | 0,9838 |

Le test avait déjà été lu une fois pour LightGBM. Le choix du modèle ne s'appuie que sur la validation et le 2022-09-09.

## Surapprentissage

| Jeu | recall_at_k | pr_auc | roc_auc |
|---|---|---|---|
| Train | 0,5067 | 0,6098 | 0,9965 |
| Validation (08/09) | 0,3766 | 0,4627 | 0,9828 |
| Arbitrage (09/09) | 0,2043 | 0,1971 | 0,9709 |
| Test (10/09) | 0,4434 | 0,5064 | 0,9838 |

L'écart entre train et validation montre un surapprentissage modéré. Les résultats varient beaucoup d'un jour à l'autre : le 09/09 est nettement plus difficile, pour les deux modèles. Trois jours d'évaluation ne suffisent pas pour annoncer une performance stable.

## Ce qui change

- `model.main: xgboost` dans `params.yaml`. `train.py` sait entraîner les deux familles.
- Seuil recalibré sur la validation : 0,0665 au lieu de 0,9999999999994671. K reste 300. Le score n'est pas une probabilité calibrée.
- `artifacts/versions/<n>` garde l'export complet de chaque version, suivi par DVC.
- `scripts/rollback.py <n>` change l'alias MLflow **et** le modèle servi. Avant, seul l'alias bougeait.
- La console liste les alertes de la version servie. Une ancienne alerte reste accessible par son dossier et reste expliquée par le modèle qui l'a produite.
- L'image Docker installe `xgboost-cpu`, sans les bibliothèques GPU. LightGBM reste installé pour le retour arrière.

Le préprocesseur et les 50 variables sont ceux de la version 1, ajustés sur le même train.

## Entraînement

Le poste n'avait pas assez de mémoire libre pour lancer `python -m aml.models.train` en entier. Le modèle a été ajusté avec les mêmes hyperparamètres, la même graine et les mêmes données, fournies en `float32` depuis le disque. Il retrouve les métriques de validation du run `xgb-6-0.05` (`recall_at_k` 0,37662337662337664, `pr_auc` 0,46270230263623285). Il a ensuite été journalisé, enregistré et promu avec le code du projet.

## Démontrer le retour arrière

```powershell
python scripts/rollback.py 1
# redémarrer l'API : /health répond "model_version": "1"
python scripts/rollback.py 2
# redémarrer l'API : /health répond "model_version": "2"
```

`daily_runs` garde une ligne par jour. Pour afficher les compteurs de la version remise en service, relancer `python -m aml.flows.daily_scoring --from 2022-09-10 --to 2022-09-10` : les alertes existantes ne sont pas dupliquées.

## Limite : les formats de paiement

Le jour du test, 416 des 442 transactions positives sont des virements ACH. La version 2 retrouve 54,8 % des positifs ACH au-dessus du seuil, et aucun des 26 autres. La version 1 avait la même limite (13,7 % des positifs ACH, aucun des autres). C'est en partie une propriété du générateur synthétique. Un analyste ne doit pas conclure qu'un virement d'un autre format est sans risque. Détail : `reports/fairness.json`.
